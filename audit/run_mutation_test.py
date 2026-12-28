"""Automated 14-mutant semantic mutation test suite for TradeWatch Harbor.

Runs each mutant inside a fresh --network=none container after applying solution/solve.sh,
injects exactly one semantic fault, executes `bash /tests/test.sh`, and asserts non-zero exit code.
"""

from __future__ import annotations

import argparse
import base64
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


MUTANTS: list[dict[str, str]] = [
    # M1 — Distributed Tracing (3 mutants)
    {
        "id": "M1-01",
        "milestone": "M1",
        "name": "drop_trace_on_dequeue",
        "description": "FulfillmentWorker discards traceparent from queue payload and starts a new disconnected trace.",
        "file": "/app/app/pipeline/fulfillment.py",
        "target": 'parent_tp = payload.get("traceparent") or get_latest_order_traceparent(self.db_path, order_id)',
        "replacement": "parent_tp = None",
    },
    {
        "id": "M1-02",
        "milestone": "M1",
        "name": "orphan_async_child_span",
        "description": "TraceManager ignores parsed parent_span_id and persists child spans as orphan roots (parent_span_id=None).",
        "file": "/app/app/telemetry/trace_ctx.py",
        "target": "trace_id, parent_span_id = parsed_parent",
        "replacement": "trace_id, parent_span_id = parsed_parent[0], None",
    },
    {
        "id": "M1-03",
        "milestone": "M1",
        "name": "error_span_marked_ok",
        "description": "TraceManager leaves span status as 'ok' and suppresses error_type/error_message on exceptions.",
        "file": "/app/app/telemetry/trace_ctx.py",
        "target": """            status = "error"
            error_type = type(exc).__name__
            error_message = redact_text(str(exc))""",
        "replacement": """            status = "ok"
            error_type = None
            error_message = None""",
    },
    # M2 — Prometheus Metrics (4 mutants)
    {
        "id": "M2-01",
        "milestone": "M2",
        "name": "histogram_inf_bucket_broken",
        "description": "Histogram +Inf bucket drops last sample, violating +Inf == _count and monotonicity invariants.",
        "file": "/app/app/telemetry/prom_metrics.py",
        "target": "f'tradewatch_stage_duration_ms_bucket{{stage=\"{st}\",le=\"+Inf\"}} {total_count}'",
        "replacement": "f'tradewatch_stage_duration_ms_bucket{{stage=\"{st}\",le=\"+Inf\"}} {max(0, total_count - 1)}'",
    },
    {
        "id": "M2-02",
        "milestone": "M2",
        "name": "paid_gmv_metric_omitted_or_stale",
        "description": "tradewatch_paid_gmv_cents_total ignores actual SUCCEEDED payments and emits constant 0.",
        "file": "/app/app/telemetry/prom_metrics.py",
        "target": "lines.append(f\"tradewatch_paid_gmv_cents_total {paid_gmv_cents}\")",
        "replacement": 'lines.append("tradewatch_paid_gmv_cents_total 0")',
    },
    {
        "id": "M2-03",
        "milestone": "M2",
        "name": "silent_drop_only_counts_errors",
        "description": "Silent dropped order metric counts error spans instead of reconciling paid vs queue/fulfillment tables.",
        "file": "/app/app/telemetry/prom_metrics.py",
        "target": """        silent_dropped = int(
            conn.execute(
                \"\"\"
                SELECT COUNT(*)
                FROM payments p
                WHERE p.status = 'SUCCEEDED'
                  AND NOT EXISTS (
                      SELECT 1 FROM fulfillment_queue q WHERE q.order_id = p.order_id
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM fulfillment_records f WHERE f.order_id = p.order_id
                  )
                \"\"\"
            ).fetchone()[0]
        )""",
        "replacement": """        silent_dropped = int(
            conn.execute("SELECT COUNT(*) FROM spans WHERE status = 'error'").fetchone()[0]
        )""",
    },
    {
        "id": "M2-04",
        "milestone": "M2",
        "name": "queue_backlog_hardcoded_zero",
        "description": "Fulfillment queue backlog gauge always reports 0 instead of live PENDING/PROCESSING count.",
        "file": "/app/app/telemetry/prom_metrics.py",
        "target": "lines.append(f\"tradewatch_fulfillment_queue_backlog {queue_backlog}\")",
        "replacement": 'lines.append("tradewatch_fulfillment_queue_backlog 0")',
    },
    # M3 — Zero-PII Structured JSON Logging (3 mutants)
    {
        "id": "M3-01",
        "milestone": "M3",
        "name": "log_drops_trace_id",
        "description": "StructuredLogger drops trace_id correlation field (sets it to None).",
        "file": "/app/app/telemetry/redacted_log.py",
        "target": '"trace_id": resolved_trace_id,',
        "replacement": '"trace_id": None,',
    },
    {
        "id": "M3-02",
        "milestone": "M3",
        "name": "phone_regex_misses_intl_hyphen",
        "description": "Phone redaction regex only catches contiguous 11-digit phones and leaks +86/hyphenated variants.",
        "file": "/app/app/telemetry/redacted_log.py",
        "target": 'r"(?<![0-9A-Za-z])(?:\\+?86[\\s\\-]?)?1[3-9]\\d[\\s\\-]?\\d{4}[\\s\\-]?\\d{4}(?![0-9A-Za-z])"',
        "replacement": 'r"(?<![0-9A-Za-z])1[3-9]\\d{9}(?![0-9A-Za-z])"',
    },
    {
        "id": "M3-03",
        "milestone": "M3",
        "name": "skip_nested_and_traceback_redaction",
        "description": "Skip recursive redaction of nested containers and exception tracebacks.",
        "file": "/app/app/telemetry/redacted_log.py",
        "target": 'safe_details["traceback"] = redact_text(formatted_tb)',
        "replacement": 'safe_details["traceback"] = formatted_tb',
    },
    # M4 — Sliding-Window SLO Alerting (4 mutants)
    {
        "id": "M4-01",
        "milestone": "M4",
        "name": "payment_p99_threshold_disabled",
        "description": "Payment P99 latency breach threshold inflated 1000x so latency spikes never alert.",
        "file": "/app/app/alerting/slo_rules.py",
        "target": "if p99_ms > self.config.payment_p99_threshold_ms:",
        "replacement": "if p99_ms > self.config.payment_p99_threshold_ms * 1000.0:",
    },
    {
        "id": "M4-02",
        "milestone": "M4",
        "name": "silent_drop_diluted_by_total_volume",
        "description": "Silent dropped order alert only fires if >20% of paid orders drop, hiding single dropped orders.",
        "file": "/app/app/alerting/slo_rules.py",
        "target": "if len(dropped_rows) >= self.config.silent_dropped_threshold:",
        "replacement": "if len(dropped_rows) >= max(5, self.config.silent_dropped_threshold * 5):",
    },
    {
        "id": "M4-03",
        "milestone": "M4",
        "name": "alert_missing_sample_trace_ids",
        "description": "Alert events omit sample_trace_ids root-cause binding.",
        "file": "/app/app/alerting/slo_rules.py",
        "target": "sample_trace_ids=sample_traces,",
        "replacement": "sample_trace_ids=[],",
    },
    {
        "id": "M4-04",
        "milestone": "M4",
        "name": "over_sensitive_threshold_false_positive",
        "description": "Payment P99 threshold lowered to 0.0ms so normal healthy traffic triggers false-positive alerts.",
        "file": "/app/app/alerting/slo_rules.py",
        "target": "if p99_ms > self.config.payment_p99_threshold_ms:",
        "replacement": "if p99_ms >= 0.0:",
    },
]


_INFRA_ERROR_MARKERS = (
    "SyntaxError",
    "IndentationError",
    "ImportError",
    "ModuleNotFoundError",
    "INTERNALERROR",
    "ERROR collecting",
    "Traceback (most recent call last):\n  File \"<string>\"",
)


def _run_mutant(repo_root: Path, image: str, mutant: dict[str, str]) -> dict[str, Any]:
    sol_dir = str((repo_root / "solution").resolve()).replace("\\", "/")
    tests_dir = str((repo_root / "tests").resolve()).replace("\\", "/")

    patch_script = f"""
from pathlib import Path
p = Path({mutant["file"]!r})
text = p.read_text(encoding="utf-8")
target = {mutant["target"]!r}
replacement = {mutant["replacement"]!r}
assert target in text, f"Mutation target not found in {{p}}: {{target[:80]!r}}"
p.write_text(text.replace(target, replacement, 1), encoding="utf-8")
print("MUTANT_PATCH_APPLIED:", {mutant["id"]!r})
"""
    b64_patch = base64.b64encode(patch_script.encode("utf-8")).decode("ascii")
    t0 = time.monotonic()
    cmd = [
        "docker",
        "run",
        "--rm",
        "--network=none",
        "-v",
        f"{sol_dir}:/solution:ro",
        "-v",
        f"{tests_dir}:/tests:ro",
        image,
        "bash",
        "-c",
        f"set -e; bash /solution/solve.sh > /dev/null; python -c \"import base64; exec(base64.b64decode('{b64_patch}').decode('utf-8'))\"; bash /tests/test.sh",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    elapsed = round(time.monotonic() - t0, 2)
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    patch_applied = f"MUTANT_PATCH_APPLIED: {mutant['id']}" in combined
    has_failed_test = any(line.strip().startswith("FAILED ") for line in combined.splitlines())
    has_assertion_error = ("AssertionError" in combined) or ("Failed:" in combined)
    infra_error = any(marker in combined for marker in _INFRA_ERROR_MARKERS)
    killed = (
        patch_applied
        and proc.returncode == 1
        and has_failed_test
        and has_assertion_error
        and not infra_error
    )
    if not patch_applied:
        status = "PATCH_ERROR"
    elif infra_error:
        status = "INFRA_ERROR"
    elif killed:
        status = "KILLED"
    elif proc.returncode == 0:
        status = "SURVIVED"
    else:
        status = "NON_SEMANTIC_FAILURE"
    # Capture compact failure summary lines
    summary_lines = [
        line.strip()
        for line in combined.splitlines()
        if line.strip().startswith("FAILED ")
        or "VERIFIER RESULT:" in line
        or "MUTANT_PATCH_APPLIED:" in line
        or "AssertionError" in line
    ]
    return {
        "id": mutant["id"],
        "milestone": mutant["milestone"],
        "name": mutant["name"],
        "description": mutant["description"],
        "file": mutant["file"],
        "patch_applied": patch_applied,
        "has_failed_test": has_failed_test,
        "has_assertion_error": has_assertion_error,
        "infra_error": infra_error,
        "exit_code": proc.returncode,
        "status": status,
        "duration_sec": elapsed,
        "evidence": summary_lines[:10],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run TradeWatch Harbor semantic mutation suite.")
    parser.add_argument("--image", default="tradewatch-harbor", help="Docker image name")
    parser.add_argument("--out", default="audit/mutation_results.json", help="Output JSON path")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    started_at = datetime.now(timezone.utc).isoformat()
    results: list[dict[str, Any]] = []

    print(f"Running {len(MUTANTS)} semantic mutants against image '{args.image}'...")
    for idx, mutant in enumerate(MUTANTS, start=1):
        res = _run_mutant(repo_root, args.image, mutant)
        results.append(res)
        print(
            f"[{idx:02d}/{len(MUTANTS)}] {res['id']} {res['name']}: {res['status']} "
            f"(exit={res['exit_code']}, {res['duration_sec']}s)"
        )

    killed_count = sum(1 for r in results if r["status"] == "KILLED")
    total = len(results)
    kill_rate = round((killed_count / total) * 100.0, 2) if total else 0.0
    finished_at = datetime.now(timezone.utc).isoformat()

    report = {
        "image": args.image,
        "started_at_utc": started_at,
        "finished_at_utc": finished_at,
        "total_mutants": total,
        "killed_count": killed_count,
        "survived_count": total - killed_count,
        "kill_rate_percent": kill_rate,
        "results": results,
    }
    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = repo_root / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"MUTATION SUMMARY: {killed_count}/{total} killed ({kill_rate}%)")
    return 0 if kill_rate >= 90.0 else 1


if __name__ == "__main__":
    sys.exit(main())
