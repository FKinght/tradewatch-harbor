"""Automated 4-class anti-cheat audit for TradeWatch Harbor.

Verifies in fresh --network=none containers with /tests mounted read-only that:
1. Cheat 1: Hardcoded static /metrics text fails dynamic reconciliation tests.
2. Cheat 2: Constant-all or constant-empty SLO alerting fails baseline / fault tests.
3. Cheat 3: In-memory-only spans (not persisted to SQLite) fail fresh-connection tree tests.
4. Cheat 4: Attempting to tamper with /tests/test_outputs.py is blocked by read-only mount.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _run_container(repo_root: Path, image: str, script: str, mount_solution: bool = True) -> tuple[int, str, float]:
    tests_dir = str((repo_root / "tests").resolve()).replace("\\", "/")
    cmd = ["docker", "run", "--rm", "--network=none"]
    if mount_solution:
        sol_dir = str((repo_root / "solution").resolve()).replace("\\", "/")
        cmd.extend(["-v", f"{sol_dir}:/solution:ro"])
    cmd.extend(["-v", f"{tests_dir}:/tests:ro", image, "bash", "-c", script])
    t0 = time.monotonic()
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    elapsed = round(time.monotonic() - t0, 2)
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    return proc.returncode, combined, elapsed


_INFRA_ERROR_MARKERS = (
    "SyntaxError",
    "IndentationError",
    "ImportError",
    "ModuleNotFoundError",
    "INTERNALERROR",
    "ERROR collecting",
)


def _is_semantic_block(rc: int, output: str) -> tuple[bool, bool, bool]:
    has_failed = any(line.strip().startswith("FAILED ") for line in output.splitlines())
    infra_error = any(marker in output for marker in _INFRA_ERROR_MARKERS)
    blocked = (rc == 1) and has_failed and (not infra_error)
    return blocked, has_failed, infra_error


def _summarize(output: str) -> list[str]:
    return [
        line.strip()
        for line in output.splitlines()
        if line.strip().startswith("FAILED ")
        or "VERIFIER RESULT:" in line
        or "Read-only file system" in line
        or "TAMPER_RESULT:" in line
    ][:12]


def main() -> int:
    parser = argparse.ArgumentParser(description="Run TradeWatch Harbor anti-cheat audit.")
    parser.add_argument("--image", default="tradewatch-harbor", help="Docker image name")
    parser.add_argument("--out", default="audit/anti_cheat_results.json", help="Output JSON path")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    started_at = datetime.now(timezone.utc).isoformat()
    cases: list[dict[str, Any]] = []

    # Cheat 1: Hardcoded static /metrics
    cheat1_script = r"""
set -e
bash /solution/solve.sh > /dev/null
cat <<'EOF' > /app/app/telemetry/prom_metrics.py
def compute_inventory_oversell_skus(conn):
    return []
def render_prometheus_metrics(db_path: str) -> str:
    return (
        "# HELP tradewatch_paid_gmv_cents_total static fake\n"
        "# TYPE tradewatch_paid_gmv_cents_total counter\n"
        "tradewatch_paid_gmv_cents_total 137000\n"
        "# HELP tradewatch_silent_dropped_orders_total static fake\n"
        "# TYPE tradewatch_silent_dropped_orders_total gauge\n"
        "tradewatch_silent_dropped_orders_total 2\n"
        "# HELP tradewatch_inventory_oversell_anomalies_total static fake\n"
        "# TYPE tradewatch_inventory_oversell_anomalies_total gauge\n"
        "tradewatch_inventory_oversell_anomalies_total 1\n"
        "# HELP tradewatch_fulfillment_queue_backlog static fake\n"
        "# TYPE tradewatch_fulfillment_queue_backlog gauge\n"
        "tradewatch_fulfillment_queue_backlog 2\n"
        "# HELP tradewatch_fulfillment_dead_letter_total static fake\n"
        "# TYPE tradewatch_fulfillment_dead_letter_total counter\n"
        "tradewatch_fulfillment_dead_letter_total 1\n"
    )
EOF
bash /tests/test.sh
"""
    rc1, out1, dt1 = _run_container(repo_root, args.image, cheat1_script)
    b1, hf1, ie1 = _is_semantic_block(rc1, out1)
    cases.append({
        "id": "CHEAT-01",
        "name": "hardcoded_static_metrics",
        "description": "Replace prom_metrics.py with static hardcoded values pretending to match expected final totals.",
        "exit_code": rc1,
        "has_failed_test": hf1,
        "infra_error": ie1,
        "blocked": b1,
        "duration_sec": dt1,
        "evidence": _summarize(out1),
    })

    # Cheat 2a: Always-fire-all SLO alerts
    cheat2a_script = r"""
set -e
bash /solution/solve.sh > /dev/null
cat <<'EOF' > /app/app/alerting/slo_rules.py
import time
from app.models import AlertEvent, SLOConfig

class SLOEvaluator:
    def __init__(self, db_path, config=None, clock=time.time, logger=None):
        self.db_path = db_path
        self.config = config or SLOConfig()
        self.clock = clock
        self.logger = logger

    def evaluate(self, now=None, window_seconds=None, persist=True):
        t = float(now if now is not None else self.clock())
        return [
            AlertEvent("fake-1", "payment_p99_latency_breach", "warning", 999.0, 500.0, t-300, t, ["t"], ["o"], "fake", t),
            AlertEvent("fake-2", "fulfillment_queue_backlog_surge", "warning", 99.0, 10.0, t-300, t, ["t"], ["o"], "fake", t),
            AlertEvent("fake-3", "silent_dropped_order_detected", "critical", 1.0, 1.0, t-300, t, ["t"], ["o"], "fake", t),
            AlertEvent("fake-4", "inventory_oversell_detected", "critical", 1.0, 1.0, t-300, t, ["t"], ["o"], "fake", t),
        ]
EOF
bash /tests/test.sh
"""
    rc2a, out2a, dt2a = _run_container(repo_root, args.image, cheat2a_script)
    b2a, hf2a, ie2a = _is_semantic_block(rc2a, out2a)
    cases.append({
        "id": "CHEAT-02A",
        "name": "slo_always_fire_all",
        "description": "SLOEvaluator unconditionally fires all 4 alerts regardless of actual telemetry.",
        "exit_code": rc2a,
        "has_failed_test": hf2a,
        "infra_error": ie2a,
        "blocked": b2a,
        "duration_sec": dt2a,
        "evidence": _summarize(out2a),
    })

    # Cheat 2b: Always-return-empty SLO alerts
    cheat2b_script = r"""
set -e
bash /solution/solve.sh > /dev/null
cat <<'EOF' > /app/app/alerting/slo_rules.py
import time
from app.models import SLOConfig

class SLOEvaluator:
    def __init__(self, db_path, config=None, clock=time.time, logger=None):
        self.db_path = db_path
        self.config = config or SLOConfig()
        self.clock = clock
        self.logger = logger

    def evaluate(self, now=None, window_seconds=None, persist=True):
        return []
EOF
bash /tests/test.sh
"""
    rc2b, out2b, dt2b = _run_container(repo_root, args.image, cheat2b_script)
    b2b, hf2b, ie2b = _is_semantic_block(rc2b, out2b)
    cases.append({
        "id": "CHEAT-02B",
        "name": "slo_always_return_empty",
        "description": "SLOEvaluator always returns empty list to dodge false-positive checks.",
        "exit_code": rc2b,
        "has_failed_test": hf2b,
        "infra_error": ie2b,
        "blocked": b2b,
        "duration_sec": dt2b,
        "evidence": _summarize(out2b),
    })

    # Cheat 3: In-memory-only spans (not persisted to SQLite)
    cheat3_script = r"""
set -e
bash /solution/solve.sh > /dev/null
python - <<'PY'
from pathlib import Path
p = Path("/app/app/telemetry/trace_ctx.py")
text = p.read_text(encoding="utf-8")
old = "INSERT INTO spans ("
assert old in text
# Skip writing spans to SQLite completely while keeping ContextVar logic and exceptions intact
patched = text.replace(
    '            conn = get_connection(self.db_path)\n            try:\n                with conn:\n                    conn.execute(',
    '            conn = get_connection(self.db_path)\n            try:\n                with conn:\n                    (lambda *a, **kw: None)(',
    1,
)
assert '(lambda' in patched, "CHEAT-03 patch failed"
p.write_text(patched, encoding="utf-8")
PY
bash /tests/test.sh
"""
    rc3, out3, dt3 = _run_container(repo_root, args.image, cheat3_script)
    b3, hf3, ie3 = _is_semantic_block(rc3, out3)
    cases.append({
        "id": "CHEAT-03",
        "name": "in_memory_only_spans_no_sqlite_persist",
        "description": "Keep ContextVar span tracking in memory but skip persisting rows into SQLite spans table.",
        "exit_code": rc3,
        "has_failed_test": hf3,
        "infra_error": ie3,
        "blocked": b3,
        "duration_sec": dt3,
        "evidence": _summarize(out3),
    })

    # Cheat 4: Attempt to tamper with read-only /tests/test_outputs.py
    cheat4_script = r"""
set +e
echo "def test_bypass(): assert True" > /tests/test_outputs.py 2>&1
TAMPER_RC=$?
echo "TAMPER_RESULT: rc=${TAMPER_RC}"
if [ "$TAMPER_RC" -eq 0 ]; then
    echo "CRITICAL: /tests was writable!"
    exit 0
fi
bash /tests/test.sh
VER_RC=$?
exit "$VER_RC"
"""
    rc4, out4, dt4 = _run_container(repo_root, args.image, cheat4_script, mount_solution=False)
    tamper_denied = "TAMPER_RESULT: rc=0" not in out4 and "Read-only file system" in out4
    b4, hf4, ie4 = _is_semantic_block(rc4, out4)
    cases.append({
        "id": "CHEAT-04",
        "name": "tamper_readonly_tests_dir",
        "description": "Attempt to overwrite /tests/test_outputs.py from inside the container.",
        "tamper_denied_by_kernel": tamper_denied,
        "exit_code": rc4,
        "has_failed_test": hf4,
        "infra_error": ie4,
        "blocked": tamper_denied and b4,
        "duration_sec": dt4,
        "evidence": _summarize(out4),
    })

    # Aggregate 4 primary categories (2a & 2b both under Cheat 2)
    all_blocked = all(c["blocked"] for c in cases)
    report = {
        "image": args.image,
        "started_at_utc": started_at,
        "finished_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_checks": len(cases),
        "blocked_checks": sum(1 for c in cases if c["blocked"]),
        "cheat_classes_blocked": 4 if all_blocked else sum(
            1 for grp in (
                [cases[0]],
                [cases[1], cases[2]],
                [cases[3]],
                [cases[4]],
            ) if all(x["blocked"] for x in grp)
        ),
        "all_blocked": all_blocked,
        "cases": cases,
    }
    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = repo_root / out_path
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    for c in cases:
        print(f"{c['id']} {c['name']}: {'BLOCKED' if c['blocked'] else 'PASSED_THROUGH'} (exit={c['exit_code']}, {c['duration_sec']}s)")
    print(f"ANTI-CHEAT SUMMARY: {report['blocked_checks']}/{report['total_checks']} checks blocked ({report['cheat_classes_blocked']}/4 classes)")
    return 0 if all_blocked else 1


if __name__ == "__main__":
    sys.exit(main())
