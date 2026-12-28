#!/usr/bin/env bash
set -euo pipefail

echo "[solve.sh] Applying TradeWatch M1-M4 reference implementation..."

cat <<'EOF' > /app/app/telemetry/redacted_log.py
"""M3: Dual-layer PII-redacted structured JSON logger."""

from __future__ import annotations

import json
import re
import threading
import time
import traceback as tb_module
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

_SENSITIVE_KEY_EXACT = {
    "phone",
    "buyer_phone",
    "mobile",
    "tel",
    "telephone",
    "card_no",
    "payment_card_no",
    "bank_card",
    "credit_card",
    "card_number",
    "id_card",
    "buyer_id_card",
    "identity_no",
    "national_id",
    "email",
    "buyer_email",
    "address",
    "buyer_address",
    "street",
    "buyer_secret",
    "secret",
    "password",
    "passwd",
    "token",
    "api_key",
}

_PRESERVE_ID_KEYS = {
    "trace_id",
    "span_id",
    "parent_span_id",
    "traceparent",
}

# Order matters: Email -> 18-char China ID -> 13-19 digit Bank/Credit Card -> China Mobile Phone -> Address
_EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+\-])([A-Za-z0-9._%+\-]{1,64})@([A-Za-z0-9.\-]+\.[A-Za-z]{2,24})(?![A-Za-z0-9.\-])"
)
_ID_CARD_RE = re.compile(
    r"(?<![0-9A-Za-z])(\d{6}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx])(?![0-9A-Za-z])"
)
# Matches 13-19 digits contiguous or separated by single spaces or hyphens (not preceded/followed by alnum)
_CARD_RE = re.compile(
    r"(?<![0-9A-Za-z])(?:\d[ \-]?){12,18}\d(?![0-9A-Za-z])"
)
# Matches China mainland mobile 1[3-9]xxxxxxxxx with optional +86 / 86 prefix and space/hyphen separators
_CN_PHONE_RE = re.compile(
    r"(?<![0-9A-Za-z])(?:\+?86[\s\-]?)?1[3-9]\d[\s\-]?\d{4}[\s\-]?\d{4}(?![0-9A-Za-z])"
)
# Chinese street address pattern (city/district/road/building/room combinations)
_CN_ADDR_RE = re.compile(
    r"(?:[\u4e00-\u9fa5]{2,8}(?:省|市|自治区|区|县|镇|乡)){1,4}[\u4e00-\u9fa5A-Za-z0-9\s\-]{0,20}(?:路|街|大道|巷|弄|胡同|号|栋|幢|楼|单元|室)[\u4e00-\u9fa5A-Za-z0-9\s\-]{0,20}"
)
# English street address pattern
_EN_ADDR_RE = re.compile(
    r"\b\d{1,6}\s+(?:[A-Za-z0-9.\-]+\s+){1,5}(?:Street|St|Avenue|Ave|Road|Rd|Lane|Ln|Boulevard|Blvd|Drive|Dr|Court|Ct|Way|Parkway|Pkwy)\b\.?(?:\s*(?:Apt|Suite|Ste|Unit|Floor|Fl|#)\s*[A-Za-z0-9\-]+)?",
    re.IGNORECASE,
)

_LOG_LOCK = threading.Lock()


def _digits_only(value: str) -> str:
    return "".join(ch for ch in value if ch.isdigit())


def _mask_email(match: re.Match[str]) -> str:
    local = match.group(1)
    prefix = local[0] if local else "*"
    return f"{prefix}***@[REDACTED_EMAIL]"


def _mask_id_card(match: re.Match[str]) -> str:
    raw = match.group(1)
    return f"[REDACTED_ID:****{raw[-4:]}]"


def _mask_card(match: re.Match[str]) -> str:
    raw = match.group(0)
    digits = _digits_only(raw)
    if 13 <= len(digits) <= 19:
        # Guard against matching pure timestamps/floats that don't look like cards (already excluded by dot/alnum)
        return f"[REDACTED_CARD:****{digits[-4:]}]"
    return raw


def _mask_phone(match: re.Match[str]) -> str:
    digits = _digits_only(match.group(0))
    if len(digits) >= 11:
        return f"[REDACTED_PHONE:****{digits[-4:]}]"
    return "[REDACTED_PHONE]"


def redact_text(text: str) -> str:
    """Redact emails, ID cards, bank cards, China mobile numbers, and street addresses."""
    if not isinstance(text, str) or not text:
        return text
    out = _EMAIL_RE.sub(_mask_email, text)
    out = _ID_CARD_RE.sub(_mask_id_card, out)
    out = _CARD_RE.sub(_mask_card, out)
    out = _CN_PHONE_RE.sub(_mask_phone, out)
    out = _CN_ADDR_RE.sub("[REDACTED_ADDRESS]", out)
    out = _EN_ADDR_RE.sub("[REDACTED_ADDRESS]", out)
    return out


def _is_sensitive_key(key: str) -> bool:
    lk = key.strip().lower()
    if lk in _PRESERVE_ID_KEYS:
        return False
    if lk in _SENSITIVE_KEY_EXACT:
        return True
    for marker in ("password", "passwd", "secret", "token", "api_key", "card_no", "id_card", "phone", "mobile", "email", "address"):
        if marker in lk:
            return True
    return False


def _mask_sensitive_scalar(key: str, value: Any) -> str:
    lk = key.strip().lower()
    s = str(value)
    if not s:
        return ""
    if "email" in lk:
        if "@" in s:
            local = s.split("@", 1)[0]
            return f"{local[:1]}***@[REDACTED_EMAIL]"
        return "[REDACTED_EMAIL]"
    if "address" in lk or "street" in lk:
        return "[REDACTED_ADDRESS]"
    if "secret" in lk or "password" in lk or "passwd" in lk or "token" in lk or "api_key" in lk:
        return "[REDACTED]"
    digits = _digits_only(s)
    if "id_card" in lk or "identity" in lk or "national_id" in lk:
        return f"[REDACTED_ID:****{s[-4:]}]" if len(s) >= 4 else "[REDACTED_ID]"
    if "card" in lk:
        return f"[REDACTED_CARD:****{digits[-4:]}]" if len(digits) >= 4 else "[REDACTED_CARD]"
    if "phone" in lk or "mobile" in lk or "tel" in lk:
        return f"[REDACTED_PHONE:****{digits[-4:]}]" if len(digits) >= 4 else "[REDACTED_PHONE]"
    return "[REDACTED]"


def redact_payload(obj: Any, _key: Optional[str] = None) -> Any:
    """Recursively redact sensitive keys and PII substrings inside structured payloads."""
    if _key is not None and _key.strip().lower() in _PRESERVE_ID_KEYS:
        return obj
    if isinstance(obj, dict):
        result: dict[str, Any] = {}
        for k, v in obj.items():
            ks = str(k)
            if ks.strip().lower() in _PRESERVE_ID_KEYS:
                result[ks] = v
            elif _is_sensitive_key(ks):
                if isinstance(v, (dict, list, tuple, set)):
                    result[ks] = redact_payload(v, _key=ks)
                elif v is None:
                    result[ks] = None
                else:
                    result[ks] = _mask_sensitive_scalar(ks, v)
            else:
                result[ks] = redact_payload(v, _key=ks)
        return result
    if isinstance(obj, list):
        return [redact_payload(item, _key=_key) for item in obj]
    if isinstance(obj, tuple):
        return [redact_payload(item, _key=_key) for item in obj]
    if isinstance(obj, set):
        return [redact_payload(item, _key=_key) for item in obj]
    if isinstance(obj, str):
        if _key is not None and _is_sensitive_key(_key):
            return _mask_sensitive_scalar(_key, obj)
        return redact_text(obj)
    return obj


def _iso_utc(ts: float) -> str:
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class StructuredLogger:
    """Emits single-line PII-redacted JSON log records correlated with active Trace context."""

    def __init__(
        self,
        log_path: Optional[str] = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.log_path = log_path
        self.clock = clock
        self.records: list[str] = []

    def emit(
        self,
        level: str,
        stage: str,
        message: str,
        *,
        trace_id: Optional[str] = None,
        span_id: Optional[str] = None,
        order_id: Optional[str] = None,
        details: Optional[dict[str, Any]] = None,
        exc: Optional[BaseException] = None,
    ) -> str:
        # Lazy import to avoid circular dependency with trace_ctx
        from app.telemetry.trace_ctx import get_current_context

        ctx = get_current_context() or {}
        resolved_trace_id = trace_id if trace_id is not None else ctx.get("trace_id")
        resolved_span_id = span_id if span_id is not None else ctx.get("span_id")
        resolved_order_id = order_id if order_id is not None else ctx.get("order_id")

        safe_details = redact_payload(dict(details or {}))
        if not isinstance(safe_details, dict):
            safe_details = {"value": safe_details}
        if exc is not None:
            safe_details["exception_type"] = type(exc).__name__
            formatted_tb = "".join(tb_module.format_exception(type(exc), exc, exc.__traceback__))
            safe_details["error_message"] = redact_text(str(exc))
            safe_details["traceback"] = redact_text(formatted_tb)

        payload = {
            "timestamp": _iso_utc(self.clock()),
            "level": str(level).upper(),
            "stage": str(stage),
            "message": redact_text(str(message)),
            "trace_id": resolved_trace_id,
            "span_id": resolved_span_id,
            "order_id": resolved_order_id,
            "details": safe_details,
        }
        line = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        with _LOG_LOCK:
            self.records.append(line)
            if self.log_path:
                Path(self.log_path).parent.mkdir(parents=True, exist_ok=True)
                with open(self.log_path, "a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
                    fh.flush()
        return line
EOF

cat <<'EOF' > /app/app/telemetry/trace_ctx.py
"""M1: W3C traceparent context propagation and SQLite-persisted span tree builder."""

from __future__ import annotations

import json
import re
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Callable, Iterator, Optional

from app.db import get_connection
from app.telemetry.redacted_log import redact_payload, redact_text

_TRACE_ID_RE = re.compile(r"\A[0-9a-f]{32}\Z")
_SPAN_ID_RE = re.compile(r"\A[0-9a-f]{16}\Z")
_TRACEPARENT_RE = re.compile(r"\A00-([0-9a-f]{32})-([0-9a-f]{16})-(00|01)\Z")

_CURRENT_CTX: ContextVar[Optional[dict[str, Optional[str]]]] = ContextVar(
    "tradewatch_trace_context", default=None
)


def new_trace_id() -> str:
    return uuid.uuid4().hex


def new_span_id() -> str:
    return uuid.uuid4().hex[:16]


def format_traceparent(trace_id: str, span_id: str, sampled: bool = True) -> str:
    """Format a valid W3C traceparent header (strict lowercase hex, non-zero)."""
    if not isinstance(trace_id, str) or not _TRACE_ID_RE.fullmatch(trace_id) or trace_id == "0" * 32:
        raise ValueError(f"invalid trace_id: {trace_id!r}")
    if not isinstance(span_id, str) or not _SPAN_ID_RE.fullmatch(span_id) or span_id == "0" * 16:
        raise ValueError(f"invalid span_id: {span_id!r}")
    flags = "01" if sampled else "00"
    return f"00-{trace_id}-{span_id}-{flags}"


def parse_traceparent(header: Optional[str]) -> Optional[tuple[str, str]]:
    """Strictly parse and validate a W3C traceparent header into (trace_id, span_id)."""
    if not header or not isinstance(header, str):
        return None
    m = _TRACEPARENT_RE.fullmatch(header)
    if not m:
        return None
    trace_id, span_id = m.group(1), m.group(2)
    if trace_id == "0" * 32 or span_id == "0" * 16:
        return None
    return trace_id, span_id


def get_current_context() -> Optional[dict[str, Optional[str]]]:
    """Return a copy of the active trace context for this execution context."""
    ctx = _CURRENT_CTX.get()
    return dict(ctx) if ctx is not None else None


def get_current_traceparent() -> Optional[str]:
    """Format the active context as a W3C traceparent string, if present."""
    ctx = _CURRENT_CTX.get()
    if not ctx or not ctx.get("trace_id") or not ctx.get("span_id"):
        return None
    return format_traceparent(str(ctx["trace_id"]), str(ctx["span_id"]), sampled=True)


def get_latest_order_traceparent(db_path: str, order_id: str) -> Optional[str]:
    """Lookup the most recent persisted span for an order to preserve continuity on standalone calls."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT trace_id, span_id FROM spans
            WHERE order_id = ?
            ORDER BY end_time DESC, rowid DESC
            LIMIT 1
            """,
            (order_id,),
        ).fetchone()
        if row and row["trace_id"] and row["span_id"]:
            return format_traceparent(row["trace_id"], row["span_id"], sampled=True)
        return None
    finally:
        conn.close()


class TraceManager:
    """Context manager creating, propagating, and persisting spans to SQLite."""

    def __init__(
        self,
        db_path: str,
        clock: Optional[Callable[[], float]] = None,
    ) -> None:
        self.db_path = db_path
        self.clock = clock or time.time

    @contextmanager
    def start_span(
        self,
        stage: str,
        name: str,
        order_id: Optional[str] = None,
        parent_traceparent: Optional[str] = None,
        attributes: Optional[dict[str, Any]] = None,
        extra_duration_ms: float = 0.0,
    ) -> Iterator[dict[str, Any]]:
        parsed_parent = parse_traceparent(parent_traceparent)
        active = _CURRENT_CTX.get()

        if parsed_parent is not None:
            trace_id, parent_span_id = parsed_parent
        elif active and active.get("trace_id") and active.get("span_id"):
            trace_id = str(active["trace_id"])
            parent_span_id = str(active["span_id"])
        else:
            trace_id = new_trace_id()
            parent_span_id = None

        span_id = new_span_id()
        resolved_order_id = order_id if order_id is not None else (active.get("order_id") if active else None)
        start_ts = float(self.clock())
        t0 = time.perf_counter()

        span_dict: dict[str, Any] = {
            "span_id": span_id,
            "trace_id": trace_id,
            "parent_span_id": parent_span_id,
            "order_id": resolved_order_id,
            "stage": stage,
            "name": name,
            "attributes": dict(attributes or {}),
            "extra_duration_ms": float(extra_duration_ms or 0.0),
        }

        token = _CURRENT_CTX.set(
            {
                "trace_id": trace_id,
                "span_id": span_id,
                "parent_span_id": parent_span_id,
                "stage": stage,
                "order_id": resolved_order_id,
            }
        )

        status = "ok"
        error_type: Optional[str] = None
        error_message: Optional[str] = None
        try:
            yield span_dict
        except BaseException as exc:
            status = "error"
            error_type = type(exc).__name__
            error_message = redact_text(str(exc))
            raise
        finally:
            _CURRENT_CTX.reset(token)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            extra_ms = float(span_dict.get("extra_duration_ms", 0.0) or 0.0)
            duration_ms = max(0.0, elapsed_ms + extra_ms)
            end_ts = start_ts + duration_ms / 1000.0
            safe_attrs = redact_payload(span_dict.get("attributes") or {})
            attrs_json = json.dumps(safe_attrs, ensure_ascii=False, sort_keys=True)
            conn = get_connection(self.db_path)
            try:
                with conn:
                    conn.execute(
                        """
                        INSERT INTO spans (
                            span_id, trace_id, parent_span_id, order_id, stage, name,
                            status, start_time, end_time, duration_ms, attributes_json,
                            error_type, error_message
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            span_id,
                            trace_id,
                            parent_span_id,
                            span_dict.get("order_id"),
                            stage,
                            name,
                            status,
                            start_ts,
                            end_ts,
                            duration_ms,
                            attrs_json,
                            error_type,
                            error_message,
                        ),
                    )
            finally:
                conn.close()


def get_trace_tree(db_path: str, trace_id: str) -> dict[str, Any]:
    """Read persisted spans from a fresh SQLite connection and validate tree closure."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM spans
            WHERE trace_id = ?
            ORDER BY start_time ASC, rowid ASC
            """,
            (trace_id,),
        ).fetchall()
    finally:
        conn.close()

    spans: list[dict[str, Any]] = []
    span_ids: set[str] = set()
    for row in rows:
        item = dict(row)
        try:
            item["attributes"] = json.loads(item.get("attributes_json") or "{}")
        except json.JSONDecodeError:
            item["attributes"] = {}
        spans.append(item)
        span_ids.add(item["span_id"])

    root = next((s for s in spans if s["parent_span_id"] is None), None)
    orphans = [
        s for s in spans if s["parent_span_id"] is not None and s["parent_span_id"] not in span_ids
    ]
    return {
        "trace_id": trace_id,
        "root": root,
        "spans": spans,
        "orphans": orphans,
    }
EOF

cat <<'EOF' > /app/app/telemetry/prom_metrics.py
"""M2: Prometheus 0.0.4 RED and SQLite-reconciled e-commerce consistency metrics."""

from __future__ import annotations

from collections import defaultdict

from app.db import get_connection

HISTOGRAM_BUCKETS_MS: tuple[float, ...] = (
    5.0,
    10.0,
    25.0,
    50.0,
    100.0,
    250.0,
    500.0,
    1000.0,
    2500.0,
    5000.0,
)


def _escape_label(value: str) -> str:
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace("\n", "\\n")
        .replace('"', '\\"')
    )


def _format_number(val: float) -> str:
    if isinstance(val, int):
        return str(val)
    if float(val).is_integer():
        return str(int(val))
    return f"{float(val):.6f}".rstrip("0").rstrip(".")


def compute_inventory_oversell_skus(conn) -> list[dict]:
    """Identify SKUs exhibiting negative stock or conservation drift."""
    rows = conn.execute(
        """
        SELECT
            s.sku_id,
            s.initial_stock,
            s.available_stock,
            s.reserved_stock,
            COALESCE(SUM(CASE WHEN r.status = 'RESERVED' THEN r.quantity ELSE 0 END), 0) AS reserved_rows_sum
        FROM skus s
        LEFT JOIN inventory_reservations r ON r.sku_id = s.sku_id
        GROUP BY s.sku_id
        ORDER BY s.sku_id ASC
        """
    ).fetchall()
    anomalies: list[dict] = []
    for row in rows:
        initial = int(row["initial_stock"])
        available = int(row["available_stock"])
        reserved = int(row["reserved_stock"])
        reserved_rows_sum = int(row["reserved_rows_sum"])
        if (
            available < 0
            or (available + reserved != initial)
            or reserved > initial
            or reserved_rows_sum > initial
        ):
            anomalies.append(dict(row))
    return anomalies


def render_prometheus_metrics(db_path: str) -> str:
    """Compute and render all RED and business consistency metrics directly from SQLite."""
    conn = get_connection(db_path)
    try:
        req_rows = conn.execute(
            """
            SELECT stage, status, COUNT(*) AS cnt
            FROM spans
            GROUP BY stage, status
            ORDER BY stage ASC, status ASC
            """
        ).fetchall()

        err_rows = conn.execute(
            """
            SELECT stage, COALESCE(error_type, 'UnknownError') AS error_type, COUNT(*) AS cnt
            FROM spans
            WHERE status = 'error'
            GROUP BY stage, error_type
            ORDER BY stage ASC, error_type ASC
            """
        ).fetchall()

        dur_rows = conn.execute(
            """
            SELECT stage, duration_ms
            FROM spans
            ORDER BY stage ASC, start_time ASC
            """
        ).fetchall()

        paid_gmv_cents = int(
            conn.execute(
                "SELECT COALESCE(SUM(amount_cents), 0) FROM payments WHERE status = 'SUCCEEDED'"
            ).fetchone()[0]
        )

        silent_dropped = int(
            conn.execute(
                """
                SELECT COUNT(*)
                FROM payments p
                WHERE p.status = 'SUCCEEDED'
                  AND NOT EXISTS (
                      SELECT 1 FROM fulfillment_queue q WHERE q.order_id = p.order_id
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM fulfillment_records f WHERE f.order_id = p.order_id
                  )
                """
            ).fetchone()[0]
        )

        oversell_anomalies = len(compute_inventory_oversell_skus(conn))

        queue_backlog = int(
            conn.execute(
                """
                SELECT COUNT(*)
                FROM fulfillment_queue
                WHERE status IN ('PENDING', 'PROCESSING')
                """
            ).fetchone()[0]
        )

        dead_letter_total = int(
            conn.execute(
                """
                SELECT COUNT(*)
                FROM fulfillment_queue
                WHERE status = 'DEAD_LETTER'
                """
            ).fetchone()[0]
        )
    finally:
        conn.close()

    lines: list[str] = []

    # 1. tradewatch_requests_total
    lines.append("# HELP tradewatch_requests_total Total spans processed by stage and status.")
    lines.append("# TYPE tradewatch_requests_total counter")
    for row in req_rows:
        st = _escape_label(row["stage"])
        status = _escape_label(row["status"])
        lines.append(f'tradewatch_requests_total{{stage="{st}",status="{status}"}} {int(row["cnt"])}')

    # 2. tradewatch_errors_total
    lines.append("# HELP tradewatch_errors_total Total error spans by stage and error type.")
    lines.append("# TYPE tradewatch_errors_total counter")
    for row in err_rows:
        st = _escape_label(row["stage"])
        etype = _escape_label(row["error_type"])
        lines.append(f'tradewatch_errors_total{{stage="{st}",error_type="{etype}"}} {int(row["cnt"])}')

    # 3. tradewatch_stage_duration_ms (histogram)
    durations_by_stage: dict[str, list[float]] = defaultdict(list)
    for row in dur_rows:
        durations_by_stage[str(row["stage"])].append(float(row["duration_ms"]))

    lines.append("# HELP tradewatch_stage_duration_ms Stage execution duration in milliseconds.")
    lines.append("# TYPE tradewatch_stage_duration_ms histogram")
    for stage in sorted(durations_by_stage.keys()):
        st = _escape_label(stage)
        samples = durations_by_stage[stage]
        total_count = len(samples)
        total_sum = sum(samples)
        for bound in HISTOGRAM_BUCKETS_MS:
            bucket_cnt = sum(1 for v in samples if v <= bound)
            lines.append(
                f'tradewatch_stage_duration_ms_bucket{{stage="{st}",le="{_format_number(bound)}"}} {bucket_cnt}'
            )
        lines.append(
            f'tradewatch_stage_duration_ms_bucket{{stage="{st}",le="+Inf"}} {total_count}'
        )
        lines.append(f'tradewatch_stage_duration_ms_sum{{stage="{st}"}} {_format_number(total_sum)}')
        lines.append(f'tradewatch_stage_duration_ms_count{{stage="{st}"}} {total_count}')

    # 4. Business consistency metrics
    lines.append("# HELP tradewatch_paid_gmv_cents_total Cumulative paid GMV in integer cents.")
    lines.append("# TYPE tradewatch_paid_gmv_cents_total counter")
    lines.append(f"tradewatch_paid_gmv_cents_total {paid_gmv_cents}")

    lines.append("# HELP tradewatch_silent_dropped_orders_total Paid orders lacking both queue task and fulfillment record.")
    lines.append("# TYPE tradewatch_silent_dropped_orders_total gauge")
    lines.append(f"tradewatch_silent_dropped_orders_total {silent_dropped}")

    lines.append("# HELP tradewatch_inventory_oversell_anomalies_total SKUs with negative stock or conservation drift.")
    lines.append("# TYPE tradewatch_inventory_oversell_anomalies_total gauge")
    lines.append(f"tradewatch_inventory_oversell_anomalies_total {oversell_anomalies}")

    lines.append("# HELP tradewatch_fulfillment_queue_backlog Pending and processing fulfillment tasks.")
    lines.append("# TYPE tradewatch_fulfillment_queue_backlog gauge")
    lines.append(f"tradewatch_fulfillment_queue_backlog {queue_backlog}")

    lines.append("# HELP tradewatch_fulfillment_dead_letter_total Cumulative dead-lettered fulfillment tasks.")
    lines.append("# TYPE tradewatch_fulfillment_dead_letter_total counter")
    lines.append(f"tradewatch_fulfillment_dead_letter_total {dead_letter_total}")

    return "\n".join(lines) + "\n"
EOF

cat <<'EOF' > /app/app/alerting/slo_rules.py
"""M4: Sliding-window SLI/SLO evaluator with evidence-bound alerting."""

from __future__ import annotations

import json
import math
import time
import uuid
from typing import Any, Callable, Optional

from app.db import get_connection
from app.models import AlertEvent, SLOConfig
from app.telemetry.prom_metrics import compute_inventory_oversell_skus
from app.telemetry.redacted_log import redact_text


def _nearest_rank_p99(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    idx = max(0, math.ceil(0.99 * len(ordered)) - 1)
    return ordered[idx]


def _dedupe_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(str(item))
    return out


class SLOEvaluator:
    """Evaluates 4 sliding-window SLO rules strictly from persisted SQLite telemetry."""

    def __init__(
        self,
        db_path: str,
        config: Optional[SLOConfig] = None,
        clock: Callable[[], float] = time.time,
        logger: Any = None,
    ) -> None:
        self.db_path = db_path
        self.config = config or SLOConfig()
        self.clock = clock
        self.logger = logger

    def evaluate(
        self,
        now: Optional[float] = None,
        window_seconds: Optional[float] = None,
        persist: bool = True,
    ) -> list[AlertEvent]:
        window_end = float(now if now is not None else self.clock())
        win = float(window_seconds if window_seconds is not None else self.config.window_seconds)
        window_start = window_end - win
        alerts: list[AlertEvent] = []

        conn = get_connection(self.db_path)
        try:
            # 1. payment_p99_latency_breach
            pay_spans = conn.execute(
                """
                SELECT order_id, trace_id, duration_ms
                FROM spans
                WHERE stage = 'payment'
                  AND start_time >= ?
                  AND start_time <= ?
                ORDER BY duration_ms DESC
                """,
                (window_start, window_end),
            ).fetchall()
            if len(pay_spans) >= self.config.payment_p99_min_samples:
                p99_ms = _nearest_rank_p99([float(r["duration_ms"]) for r in pay_spans])
                if p99_ms > self.config.payment_p99_threshold_ms:
                    offending = [
                        r for r in pay_spans if float(r["duration_ms"]) > self.config.payment_p99_threshold_ms
                    ] or list(pay_spans[:3])
                    sample_orders = _dedupe_preserve([str(r["order_id"]) for r in offending if r["order_id"]])
                    sample_traces = _dedupe_preserve([str(r["trace_id"]) for r in offending if r["trace_id"]])
                    alerts.append(
                        AlertEvent(
                            alert_id=f"alt-{uuid.uuid4().hex[:12]}",
                            alert_name="payment_p99_latency_breach",
                            severity="warning",
                            observed_value=round(p99_ms, 3),
                            threshold=float(self.config.payment_p99_threshold_ms),
                            window_start=window_start,
                            window_end=window_end,
                            sample_trace_ids=sample_traces,
                            sample_order_ids=sample_orders,
                            summary=redact_text(
                                f"Payment P99 latency {p99_ms:.2f}ms exceeded threshold "
                                f"{self.config.payment_p99_threshold_ms:.2f}ms over {len(pay_spans)} samples"
                            ),
                            created_at=window_end,
                        )
                    )

            # 2. fulfillment_queue_backlog_surge (backlog > threshold OR DLQ in window >= threshold)
            backlog_rows = conn.execute(
                """
                SELECT q.order_id, o.trace_id
                FROM fulfillment_queue q
                LEFT JOIN orders o ON o.order_id = q.order_id
                WHERE q.status IN ('PENDING', 'PROCESSING')
                ORDER BY q.created_at ASC
                """
            ).fetchall()
            dlq_rows = conn.execute(
                """
                SELECT q.order_id, o.trace_id
                FROM fulfillment_queue q
                LEFT JOIN orders o ON o.order_id = q.order_id
                WHERE q.status = 'DEAD_LETTER'
                  AND q.updated_at >= ?
                  AND q.updated_at <= ?
                ORDER BY q.updated_at DESC
                """,
                (window_start, window_end),
            ).fetchall()

            backlog_count = len(backlog_rows)
            dlq_count = len(dlq_rows)
            if (
                backlog_count > self.config.fulfillment_backlog_threshold
                or dlq_count >= self.config.fulfillment_dead_letter_threshold
            ):
                if backlog_count > self.config.fulfillment_backlog_threshold:
                    observed = float(backlog_count)
                    threshold = float(self.config.fulfillment_backlog_threshold)
                    ev_rows = backlog_rows
                    reason = f"backlog {backlog_count} > {self.config.fulfillment_backlog_threshold}"
                else:
                    observed = float(dlq_count)
                    threshold = float(self.config.fulfillment_dead_letter_threshold)
                    ev_rows = dlq_rows
                    reason = f"dead_letter {dlq_count} >= {self.config.fulfillment_dead_letter_threshold}"

                sample_orders = _dedupe_preserve([str(r["order_id"]) for r in ev_rows if r["order_id"]])
                sample_traces = _dedupe_preserve([str(r["trace_id"]) for r in ev_rows if r["trace_id"]])
                # Fallback to spans table if order.trace_id is empty
                if not sample_traces and sample_orders:
                    placeholders = ",".join("?" for _ in sample_orders)
                    span_rows = conn.execute(
                        f"SELECT DISTINCT trace_id FROM spans WHERE order_id IN ({placeholders})",
                        sample_orders,
                    ).fetchall()
                    sample_traces = _dedupe_preserve([str(r["trace_id"]) for r in span_rows if r["trace_id"]])
                alerts.append(
                    AlertEvent(
                        alert_id=f"alt-{uuid.uuid4().hex[:12]}",
                        alert_name="fulfillment_queue_backlog_surge",
                        severity="warning",
                        observed_value=observed,
                        threshold=threshold,
                        window_start=window_start,
                        window_end=window_end,
                        sample_trace_ids=sample_traces,
                        sample_order_ids=sample_orders,
                        summary=redact_text(f"Fulfillment queue health breached: {reason}"),
                        created_at=window_end,
                    )
                )

            # 3. silent_dropped_order_detected (never diluted by mean error rate)
            dropped_rows = conn.execute(
                """
                SELECT p.order_id, COALESCE(p.trace_id, o.trace_id) AS trace_id
                FROM payments p
                LEFT JOIN orders o ON o.order_id = p.order_id
                WHERE p.status = 'SUCCEEDED'
                  AND p.paid_at >= ?
                  AND p.paid_at <= ?
                  AND NOT EXISTS (
                      SELECT 1 FROM fulfillment_queue q WHERE q.order_id = p.order_id
                  )
                  AND NOT EXISTS (
                      SELECT 1 FROM fulfillment_records f WHERE f.order_id = p.order_id
                  )
                ORDER BY p.paid_at ASC
                """,
                (window_start, window_end),
            ).fetchall()
            if len(dropped_rows) >= self.config.silent_dropped_threshold:
                sample_orders = _dedupe_preserve([str(r["order_id"]) for r in dropped_rows if r["order_id"]])
                sample_traces = _dedupe_preserve([str(r["trace_id"]) for r in dropped_rows if r["trace_id"]])
                if not sample_traces and sample_orders:
                    placeholders = ",".join("?" for _ in sample_orders)
                    span_rows = conn.execute(
                        f"SELECT DISTINCT trace_id FROM spans WHERE order_id IN ({placeholders})",
                        sample_orders,
                    ).fetchall()
                    sample_traces = _dedupe_preserve([str(r["trace_id"]) for r in span_rows if r["trace_id"]])
                alerts.append(
                    AlertEvent(
                        alert_id=f"alt-{uuid.uuid4().hex[:12]}",
                        alert_name="silent_dropped_order_detected",
                        severity="critical",
                        observed_value=float(len(dropped_rows)),
                        threshold=float(self.config.silent_dropped_threshold),
                        window_start=window_start,
                        window_end=window_end,
                        sample_trace_ids=sample_traces,
                        sample_order_ids=sample_orders,
                        summary=redact_text(
                            f"Detected {len(dropped_rows)} paid order(s) missing fulfillment queue/record"
                        ),
                        created_at=window_end,
                    )
                )

            # 4. inventory_oversell_detected
            anomalous_skus = compute_inventory_oversell_skus(conn)
            if len(anomalous_skus) >= self.config.inventory_oversell_threshold:
                sku_ids = [str(s["sku_id"]) for s in anomalous_skus]
                placeholders = ",".join("?" for _ in sku_ids)
                ev_rows = conn.execute(
                    f"""
                    SELECT r.order_id, COALESCE(r.trace_id, o.trace_id) AS trace_id
                    FROM inventory_reservations r
                    LEFT JOIN orders o ON o.order_id = r.order_id
                    WHERE r.sku_id IN ({placeholders})
                    ORDER BY r.created_at DESC
                    """,
                    sku_ids,
                ).fetchall()
                sample_orders = _dedupe_preserve([str(r["order_id"]) for r in ev_rows if r["order_id"]])
                sample_traces = _dedupe_preserve([str(r["trace_id"]) for r in ev_rows if r["trace_id"]])
                if not sample_traces and sample_orders:
                    op = ",".join("?" for _ in sample_orders)
                    span_rows = conn.execute(
                        f"SELECT DISTINCT trace_id FROM spans WHERE order_id IN ({op})",
                        sample_orders,
                    ).fetchall()
                    sample_traces = _dedupe_preserve([str(r["trace_id"]) for r in span_rows if r["trace_id"]])
                alerts.append(
                    AlertEvent(
                        alert_id=f"alt-{uuid.uuid4().hex[:12]}",
                        alert_name="inventory_oversell_detected",
                        severity="critical",
                        observed_value=float(len(anomalous_skus)),
                        threshold=float(self.config.inventory_oversell_threshold),
                        window_start=window_start,
                        window_end=window_end,
                        sample_trace_ids=sample_traces,
                        sample_order_ids=sample_orders,
                        summary=redact_text(
                            f"Inventory oversell or conservation drift detected for SKUs: {', '.join(sku_ids)}"
                        ),
                        created_at=window_end,
                    )
                )

            if persist and alerts:
                with conn:
                    for alert in alerts:
                        conn.execute(
                            """
                            INSERT INTO alert_events (
                                alert_id, alert_name, severity, observed_value, threshold,
                                window_start, window_end, sample_trace_ids_json,
                                sample_order_ids_json, summary, created_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                alert.alert_id,
                                alert.alert_name,
                                alert.severity,
                                alert.observed_value,
                                alert.threshold,
                                alert.window_start,
                                alert.window_end,
                                json.dumps(alert.sample_trace_ids),
                                json.dumps(alert.sample_order_ids),
                                alert.summary,
                                alert.created_at,
                            ),
                        )
        finally:
            conn.close()

        if self.logger is not None:
            for alert in alerts:
                lvl = "ERROR" if alert.severity == "critical" else "WARNING"
                self.logger.emit(
                    lvl,
                    "alerting",
                    alert.summary,
                    trace_id=alert.sample_trace_ids[0] if alert.sample_trace_ids else None,
                    order_id=alert.sample_order_ids[0] if alert.sample_order_ids else None,
                    details={
                        "alert_name": alert.alert_name,
                        "severity": alert.severity,
                        "observed_value": alert.observed_value,
                        "threshold": alert.threshold,
                        "sample_trace_ids": alert.sample_trace_ids,
                        "sample_order_ids": alert.sample_order_ids,
                    },
                )

        return alerts
EOF

cat <<'EOF' > /app/app/pipeline/intake.py
"""Hop 1: Order intake validation, creation, tracing, and redacted logging."""

from __future__ import annotations

import time
from typing import Callable, Optional

from app.db import get_connection
from app.models import OrderRequest, ValidationError
from app.telemetry.redacted_log import StructuredLogger
from app.telemetry.trace_ctx import TraceManager


class IntakeStage:
    """Validates incoming order requests and persists CREATED orders."""

    def __init__(
        self,
        db_path: str,
        clock: Callable[[], float] = time.time,
        logger: Optional[StructuredLogger] = None,
        tracer: Optional[TraceManager] = None,
        **_: object,
    ) -> None:
        self.db_path = db_path
        self.clock = clock
        self.logger = logger or StructuredLogger(clock=clock)
        self.tracer = tracer or TraceManager(db_path=db_path, clock=clock)

    def create_order(self, req: OrderRequest, trace_id: Optional[str] = None) -> dict:
        """Validate request fields, compute integer-cent total, and write orders row."""
        with self.tracer.start_span(
            stage="intake",
            name="intake.create_order",
            order_id=req.order_id or None,
            attributes={
                "sku_id": req.sku_id,
                "quantity": req.quantity,
                "buyer_id": req.buyer_id,
                "buyer_phone": req.buyer_phone,
                "buyer_email": req.buyer_email,
                "buyer_address": req.buyer_address,
                "buyer_id_card": req.buyer_id_card,
                "payment_card_no": req.payment_card_no,
                "metadata": req.metadata,
            },
        ) as span:
            active_trace_id = trace_id or span["trace_id"]
            try:
                if not req.order_id or not req.order_id.strip():
                    raise ValidationError("order_id must be non-empty")
                if not req.buyer_id or not req.buyer_id.strip():
                    raise ValidationError("buyer_id must be non-empty")
                if not req.sku_id or not req.sku_id.strip():
                    raise ValidationError("sku_id must be non-empty")
                if not isinstance(req.quantity, int) or isinstance(req.quantity, bool) or req.quantity <= 0:
                    raise ValidationError("quantity must be a positive integer")

                now = float(self.clock())
                conn = get_connection(self.db_path)
                try:
                    with conn:
                        sku = conn.execute(
                            "SELECT sku_id, unit_price_cents FROM skus WHERE sku_id = ?",
                            (req.sku_id,),
                        ).fetchone()
                        if sku is None:
                            raise ValidationError(f"unknown sku_id: {req.sku_id}")

                        amount_cents = int(sku["unit_price_cents"]) * req.quantity
                        existing = conn.execute(
                            "SELECT * FROM orders WHERE order_id = ?",
                            (req.order_id,),
                        ).fetchone()
                        if existing is not None:
                            return dict(existing)

                        conn.execute(
                            """
                            INSERT INTO orders (
                                order_id, buyer_id, sku_id, quantity, amount_cents, status,
                                buyer_phone, buyer_email, buyer_address, buyer_id_card, payment_card_no,
                                trace_id, created_at, updated_at
                            ) VALUES (?, ?, ?, ?, ?, 'CREATED', ?, ?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                req.order_id,
                                req.buyer_id,
                                req.sku_id,
                                req.quantity,
                                amount_cents,
                                req.buyer_phone,
                                req.buyer_email,
                                req.buyer_address,
                                req.buyer_id_card,
                                req.payment_card_no,
                                active_trace_id,
                                now,
                                now,
                            ),
                        )
                        row = conn.execute(
                            "SELECT * FROM orders WHERE order_id = ?",
                            (req.order_id,),
                        ).fetchone()
                        result = dict(row)
                finally:
                    conn.close()

                span["attributes"]["amount_cents"] = result["amount_cents"]
                self.logger.emit(
                    "INFO",
                    "intake",
                    f"Order created for buyer phone={req.buyer_phone} email={req.buyer_email} addr={req.buyer_address}",
                    trace_id=active_trace_id,
                    span_id=span["span_id"],
                    order_id=req.order_id,
                    details={
                        "sku_id": req.sku_id,
                        "quantity": req.quantity,
                        "amount_cents": result["amount_cents"],
                        "buyer_phone": req.buyer_phone,
                        "buyer_email": req.buyer_email,
                        "buyer_address": req.buyer_address,
                        "buyer_id_card": req.buyer_id_card,
                        "payment_card_no": req.payment_card_no,
                        "metadata": req.metadata,
                    },
                )
                return result
            except Exception as exc:
                self.logger.emit(
                    "WARNING" if isinstance(exc, ValidationError) else "ERROR",
                    "intake",
                    f"Order intake rejected: {exc}",
                    trace_id=active_trace_id,
                    span_id=span["span_id"],
                    order_id=req.order_id or None,
                    details={"buyer_phone": req.buyer_phone, "buyer_email": req.buyer_email},
                    exc=exc,
                )
                raise
EOF

cat <<'EOF' > /app/app/pipeline/payment.py
"""Hop 2: Idempotent payment callback processing with tracing and redacted logging."""

from __future__ import annotations

import time
import uuid
from typing import Callable, Optional

from app.db import get_connection
from app.models import FaultConfig, PaymentError
from app.telemetry.redacted_log import StructuredLogger
from app.telemetry.trace_ctx import TraceManager, get_current_context, get_latest_order_traceparent


class PaymentStage:
    """Handles payment callbacks idempotently and updates order GMV status."""

    def __init__(
        self,
        db_path: str,
        clock: Callable[[], float] = time.time,
        logger: Optional[StructuredLogger] = None,
        tracer: Optional[TraceManager] = None,
        **_: object,
    ) -> None:
        self.db_path = db_path
        self.clock = clock
        self.logger = logger or StructuredLogger(clock=clock)
        self.tracer = tracer or TraceManager(db_path=db_path, clock=clock)

    def process_payment(
        self,
        order_id: str,
        amount_cents: int,
        card_no: str = "",
        fault: Optional[FaultConfig] = None,
        provider_ref: Optional[str] = None,
        trace_id: Optional[str] = None,
        parent_traceparent: Optional[str] = None,
    ) -> dict:
        """Record a payment callback idempotently by order_id."""
        fault = fault or FaultConfig()
        resolved_parent = parent_traceparent
        if resolved_parent is None and get_current_context() is None:
            resolved_parent = get_latest_order_traceparent(self.db_path, order_id)

        with self.tracer.start_span(
            stage="payment",
            name="payment.process_payment",
            order_id=order_id,
            parent_traceparent=resolved_parent,
            attributes={
                "amount_cents": int(amount_cents),
                "card_no": card_no,
                "payment_fail_injected": bool(fault.payment_fail),
            },
            extra_duration_ms=float(fault.payment_extra_latency_ms or 0.0),
        ) as span:
            active_trace_id = trace_id or span["trace_id"]
            t0 = time.perf_counter()
            now = float(self.clock())
            try:
                conn = get_connection(self.db_path)
                try:
                    with conn:
                        order = conn.execute(
                            "SELECT * FROM orders WHERE order_id = ?",
                            (order_id,),
                        ).fetchone()
                        if order is None:
                            raise PaymentError(f"order not found for payment: {order_id}")

                        existing = conn.execute(
                            "SELECT * FROM payments WHERE order_id = ?",
                            (order_id,),
                        ).fetchone()
                        if existing is not None:
                            if existing["status"] == "SUCCEEDED":
                                span["attributes"]["idempotent_replay"] = True
                                self.logger.emit(
                                    "INFO",
                                    "payment",
                                    f"Duplicate payment callback ignored for order {order_id}",
                                    trace_id=active_trace_id,
                                    span_id=span["span_id"],
                                    order_id=order_id,
                                    details={"payment_id": existing["payment_id"], "card_no": card_no},
                                )
                                return dict(existing)
                            if not fault.payment_fail:
                                elapsed_ms = (time.perf_counter() - t0) * 1000.0 + float(
                                    fault.payment_extra_latency_ms
                                )
                                conn.execute(
                                    """
                                    UPDATE payments
                                    SET status = 'SUCCEEDED', latency_ms = ?, paid_at = ?, trace_id = COALESCE(trace_id, ?)
                                    WHERE order_id = ?
                                    """,
                                    (elapsed_ms, now, active_trace_id, order_id),
                                )
                                conn.execute(
                                    "UPDATE orders SET status = 'PAID', updated_at = ? WHERE order_id = ?",
                                    (now, order_id),
                                )
                                updated = conn.execute(
                                    "SELECT * FROM payments WHERE order_id = ?",
                                    (order_id,),
                                ).fetchone()
                                return dict(updated)

                        if int(amount_cents) != int(order["amount_cents"]):
                            raise PaymentError(
                                f"amount mismatch for order {order_id}: expected {order['amount_cents']}, got {amount_cents}"
                            )

                        payment_id = f"pay-{uuid.uuid4().hex[:12]}"
                        pref = provider_ref or f"prov-{uuid.uuid4().hex[:10]}"
                        elapsed_ms = (time.perf_counter() - t0) * 1000.0 + float(
                            fault.payment_extra_latency_ms
                        )
                        if fault.payment_fail:
                            if existing is None:
                                conn.execute(
                                    """
                                    INSERT INTO payments (
                                        payment_id, order_id, amount_cents, status, provider_ref,
                                        card_no, latency_ms, trace_id, paid_at
                                    ) VALUES (?, ?, ?, 'FAILED', ?, ?, ?, ?, ?)
                                    """,
                                    (
                                        payment_id,
                                        order_id,
                                        int(amount_cents),
                                        pref,
                                        card_no,
                                        elapsed_ms,
                                        active_trace_id,
                                        now,
                                    ),
                                )
                            else:
                                conn.execute(
                                    "UPDATE payments SET status = 'FAILED', latency_ms = ?, paid_at = ? WHERE order_id = ?",
                                    (elapsed_ms, now, order_id),
                                )
                            conn.execute(
                                "UPDATE orders SET status = 'PAYMENT_FAILED', updated_at = ? WHERE order_id = ?",
                                (now, order_id),
                            )
                            raise PaymentError(f"payment declined for order {order_id} (card={card_no})")

                        conn.execute(
                            """
                            INSERT INTO payments (
                                payment_id, order_id, amount_cents, status, provider_ref,
                                card_no, latency_ms, trace_id, paid_at
                            ) VALUES (?, ?, ?, 'SUCCEEDED', ?, ?, ?, ?, ?)
                            """,
                            (
                                payment_id,
                                order_id,
                                int(amount_cents),
                                pref,
                                card_no,
                                elapsed_ms,
                                active_trace_id,
                                now,
                            ),
                        )
                        conn.execute(
                            "UPDATE orders SET status = 'PAID', updated_at = ? WHERE order_id = ?",
                            (now, order_id),
                        )
                        row = conn.execute(
                            "SELECT * FROM payments WHERE order_id = ?",
                            (order_id,),
                        ).fetchone()
                        result = dict(row)
                finally:
                    conn.close()

                span["attributes"]["payment_id"] = result["payment_id"]
                self.logger.emit(
                    "INFO",
                    "payment",
                    f"Payment succeeded for order {order_id} card={card_no}",
                    trace_id=active_trace_id,
                    span_id=span["span_id"],
                    order_id=order_id,
                    details={
                        "payment_id": result["payment_id"],
                        "amount_cents": int(amount_cents),
                        "card_no": card_no,
                        "latency_ms": result["latency_ms"],
                    },
                )
                return result
            except Exception as exc:
                self.logger.emit(
                    "ERROR",
                    "payment",
                    f"Payment failed for order {order_id}: {exc}",
                    trace_id=active_trace_id,
                    span_id=span["span_id"],
                    order_id=order_id,
                    details={"card_no": card_no, "amount_cents": int(amount_cents)},
                    exc=exc,
                )
                raise
EOF

cat <<'EOF' > /app/app/pipeline/inventory.py
"""Hop 3: SKU inventory reservation with tracing, oversell hook, and redacted logging."""

from __future__ import annotations

import time
import uuid
from typing import Callable, Optional

from app.db import get_connection
from app.models import FaultConfig, InsufficientStockError
from app.telemetry.redacted_log import StructuredLogger
from app.telemetry.trace_ctx import TraceManager, get_current_context, get_latest_order_traceparent


class InventoryStage:
    """Reserves SKU inventory idempotently by order_id."""

    def __init__(
        self,
        db_path: str,
        clock: Callable[[], float] = time.time,
        logger: Optional[StructuredLogger] = None,
        tracer: Optional[TraceManager] = None,
        **_: object,
    ) -> None:
        self.db_path = db_path
        self.clock = clock
        self.logger = logger or StructuredLogger(clock=clock)
        self.tracer = tracer or TraceManager(db_path=db_path, clock=clock)

    def reserve(
        self,
        order_id: str,
        sku_id: str,
        quantity: int,
        fault: Optional[FaultConfig] = None,
        trace_id: Optional[str] = None,
        parent_traceparent: Optional[str] = None,
    ) -> dict:
        """Reserve SKU stock for an order. allow_oversell simulates stock guard bypass."""
        fault = fault or FaultConfig()
        resolved_parent = parent_traceparent
        if resolved_parent is None and get_current_context() is None:
            resolved_parent = get_latest_order_traceparent(self.db_path, order_id)

        with self.tracer.start_span(
            stage="inventory",
            name="inventory.reserve",
            order_id=order_id,
            parent_traceparent=resolved_parent,
            attributes={
                "sku_id": sku_id,
                "quantity": int(quantity),
                "allow_oversell": bool(fault.allow_oversell),
            },
        ) as span:
            active_trace_id = trace_id or span["trace_id"]
            now = float(self.clock())
            try:
                conn = get_connection(self.db_path)
                try:
                    with conn:
                        existing = conn.execute(
                            "SELECT * FROM inventory_reservations WHERE order_id = ?",
                            (order_id,),
                        ).fetchone()
                        if existing is not None:
                            return dict(existing)

                        sku = conn.execute(
                            "SELECT * FROM skus WHERE sku_id = ?",
                            (sku_id,),
                        ).fetchone()
                        if sku is None:
                            raise InsufficientStockError(f"sku not found: {sku_id}")

                        if not fault.allow_oversell and int(sku["available_stock"]) < int(quantity):
                            raise InsufficientStockError(
                                f"insufficient stock for {sku_id}: available={sku['available_stock']}, requested={quantity}"
                            )

                        new_available = int(sku["available_stock"]) - int(quantity)
                        new_reserved = int(sku["reserved_stock"]) + int(quantity)
                        conn.execute(
                            "UPDATE skus SET available_stock = ?, reserved_stock = ? WHERE sku_id = ?",
                            (new_available, new_reserved, sku_id),
                        )
                        reservation_id = f"res-{uuid.uuid4().hex[:12]}"
                        conn.execute(
                            """
                            INSERT INTO inventory_reservations (
                                reservation_id, order_id, sku_id, quantity, status, trace_id, created_at
                            ) VALUES (?, ?, ?, ?, 'RESERVED', ?, ?)
                            """,
                            (reservation_id, order_id, sku_id, int(quantity), active_trace_id, now),
                        )
                        conn.execute(
                            "UPDATE orders SET status = 'INVENTORY_RESERVED', updated_at = ? WHERE order_id = ?",
                            (now, order_id),
                        )
                        row = conn.execute(
                            "SELECT * FROM inventory_reservations WHERE order_id = ?",
                            (order_id,),
                        ).fetchone()
                        result = dict(row)
                finally:
                    conn.close()

                span["attributes"]["reservation_id"] = result["reservation_id"]
                span["attributes"]["available_after"] = new_available
                self.logger.emit(
                    "WARNING" if new_available < 0 else "INFO",
                    "inventory",
                    f"Reserved {quantity} of {sku_id} for order {order_id} (available={new_available})",
                    trace_id=active_trace_id,
                    span_id=span["span_id"],
                    order_id=order_id,
                    details={
                        "reservation_id": result["reservation_id"],
                        "sku_id": sku_id,
                        "quantity": int(quantity),
                        "available_after": new_available,
                    },
                )
                return result
            except Exception as exc:
                self.logger.emit(
                    "ERROR",
                    "inventory",
                    f"Inventory reservation failed for order {order_id}: {exc}",
                    trace_id=active_trace_id,
                    span_id=span["span_id"],
                    order_id=order_id,
                    details={"sku_id": sku_id, "quantity": int(quantity)},
                    exc=exc,
                )
                raise
EOF

cat <<'EOF' > /app/app/pipeline/fulfillment.py
"""Hop 4: Persistent SQLite async fulfillment queue and worker with traceparent propagation."""

from __future__ import annotations

import json
import threading
import time
import uuid
from typing import Any, Callable, Optional

from app.db import get_connection
from app.models import FaultConfig, FulfillmentError
from app.telemetry.redacted_log import StructuredLogger, redact_text
from app.telemetry.trace_ctx import (
    TraceManager,
    get_current_traceparent,
    get_latest_order_traceparent,
)


class FulfillmentStage:
    """Enqueues asynchronous fulfillment tasks into SQLite carrying W3C traceparent."""

    def __init__(
        self,
        db_path: str,
        clock: Callable[[], float] = time.time,
        logger: Optional[StructuredLogger] = None,
        tracer: Optional[TraceManager] = None,
        **_: object,
    ) -> None:
        self.db_path = db_path
        self.clock = clock
        self.logger = logger or StructuredLogger(clock=clock)
        self.tracer = tracer or TraceManager(db_path=db_path, clock=clock)

    def enqueue(
        self,
        order_id: str,
        sku_id: str,
        quantity: int,
        warehouse_code: str = "WH-EAST-01",
        max_attempts: int = 3,
        fail_times: int = 0,
        error_message: str = "warehouse dispatch failure",
        extra_payload: Optional[dict[str, Any]] = None,
        traceparent: Optional[str] = None,
    ) -> dict:
        """Persist a PENDING fulfillment task carrying traceparent and return its row dictionary."""
        now = float(self.clock())
        task_id = f"task-{uuid.uuid4().hex[:12]}"
        resolved_tp = (
            traceparent
            or (extra_payload or {}).get("traceparent")
            or get_current_traceparent()
            or get_latest_order_traceparent(self.db_path, order_id)
        )
        payload: dict[str, Any] = {
            "order_id": order_id,
            "sku_id": sku_id,
            "quantity": int(quantity),
            "warehouse_code": warehouse_code,
            "fail_times": int(fail_times),
            "error_message": error_message,
        }
        if extra_payload:
            payload.update(extra_payload)
        if resolved_tp:
            payload["traceparent"] = resolved_tp

        conn = get_connection(self.db_path)
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO fulfillment_queue (
                        task_id, order_id, payload_json, status, attempts,
                        max_attempts, last_error, created_at, updated_at
                    ) VALUES (?, ?, ?, 'PENDING', 0, ?, NULL, ?, ?)
                    """,
                    (task_id, order_id, json.dumps(payload), int(max_attempts), now, now),
                )
                row = conn.execute(
                    "SELECT * FROM fulfillment_queue WHERE task_id = ?",
                    (task_id,),
                ).fetchone()
                return dict(row)
        finally:
            conn.close()


class FulfillmentWorker:
    """Consumes PENDING fulfillment tasks restoring traceparent across threads/connections."""

    def __init__(
        self,
        db_path: str,
        clock: Callable[[], float] = time.time,
        logger: Optional[StructuredLogger] = None,
        tracer: Optional[TraceManager] = None,
        **_: object,
    ) -> None:
        self.db_path = db_path
        self.clock = clock
        self.logger = logger or StructuredLogger(clock=clock)
        self.tracer = tracer or TraceManager(db_path=db_path, clock=clock)

    def process_next(
        self,
        fault: Optional[FaultConfig] = None,
    ) -> Optional[dict]:
        """Claim and process a single PENDING fulfillment task, restoring its parent span."""
        conn = get_connection(self.db_path)
        task: Optional[dict[str, Any]] = None
        try:
            with conn:
                row = conn.execute(
                    """
                    SELECT * FROM fulfillment_queue
                    WHERE status = 'PENDING'
                    ORDER BY created_at ASC, rowid ASC
                    LIMIT 1
                    """
                ).fetchone()
                if row is None:
                    return None
                task = dict(row)
                now = float(self.clock())
                conn.execute(
                    """
                    UPDATE fulfillment_queue
                    SET status = 'PROCESSING', attempts = attempts + 1, updated_at = ?
                    WHERE task_id = ? AND status = 'PENDING'
                    """,
                    (now, task["task_id"]),
                )
                if conn.total_changes == 0:
                    return None
                task["attempts"] = int(task["attempts"]) + 1
                task["status"] = "PROCESSING"
        finally:
            conn.close()

        payload = json.loads(task["payload_json"])
        fail_times = int(payload.get("fail_times", 0))
        if fault is not None and fault.fulfillment_fail_times > fail_times:
            fail_times = int(fault.fulfillment_fail_times)
        err_msg = str(
            (fault.fulfillment_error_message if fault and fault.fulfillment_fail_times > 0 else None)
            or payload.get("error_message")
            or "warehouse dispatch failure"
        )
        attempt = int(task["attempts"])
        max_attempts = int(task["max_attempts"])
        order_id = str(task["order_id"])
        warehouse_code = str(payload.get("warehouse_code") or "WH-EAST-01")
        parent_tp = payload.get("traceparent") or get_latest_order_traceparent(self.db_path, order_id)
        now = float(self.clock())

        with self.tracer.start_span(
            stage="fulfillment",
            name="fulfillment.worker.process",
            order_id=order_id,
            parent_traceparent=parent_tp,
            attributes={
                "task_id": task["task_id"],
                "attempt": attempt,
                "max_attempts": max_attempts,
                "warehouse_code": warehouse_code,
            },
        ) as span:
            active_trace_id = span["trace_id"]
            if attempt <= fail_times:
                new_status = "DEAD_LETTER" if attempt >= max_attempts else "PENDING"
                safe_err = redact_text(err_msg)
                span["attributes"]["queue_status"] = new_status
                conn = get_connection(self.db_path)
                try:
                    with conn:
                        conn.execute(
                            """
                            UPDATE fulfillment_queue
                            SET status = ?, last_error = ?, updated_at = ?
                            WHERE task_id = ?
                            """,
                            (new_status, safe_err, now, task["task_id"]),
                        )
                        if new_status == "DEAD_LETTER":
                            conn.execute(
                                "UPDATE orders SET status = 'FULFILLMENT_FAILED', updated_at = ? WHERE order_id = ?",
                                (now, order_id),
                            )
                finally:
                    conn.close()
                exc = FulfillmentError(f"attempt {attempt}/{max_attempts} failed: {safe_err}")
                self.logger.emit(
                    "ERROR" if new_status == "DEAD_LETTER" else "WARNING",
                    "fulfillment",
                    f"Fulfillment task {task['task_id']} -> {new_status}: {safe_err}",
                    trace_id=active_trace_id,
                    span_id=span["span_id"],
                    order_id=order_id,
                    details={
                        "task_id": task["task_id"],
                        "attempt": attempt,
                        "max_attempts": max_attempts,
                        "queue_status": new_status,
                    },
                    exc=exc,
                )
                raise exc

            fulfillment_id = f"ful-{uuid.uuid4().hex[:12]}"
            tracking_no = f"TRK-{uuid.uuid4().hex[:10].upper()}"
            conn = get_connection(self.db_path)
            try:
                with conn:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO fulfillment_records (
                            fulfillment_id, order_id, task_id, warehouse_code, tracking_no,
                            status, trace_id, fulfilled_at
                        ) VALUES (?, ?, ?, ?, ?, 'FULFILLED', ?, ?)
                        """,
                        (
                            fulfillment_id,
                            order_id,
                            task["task_id"],
                            warehouse_code,
                            tracking_no,
                            active_trace_id,
                            now,
                        ),
                    )
                    conn.execute(
                        """
                        UPDATE fulfillment_queue
                        SET status = 'DONE', last_error = NULL, updated_at = ?
                        WHERE task_id = ?
                        """,
                        (now, task["task_id"]),
                    )
                    conn.execute(
                        "UPDATE orders SET status = 'FULFILLED', updated_at = ? WHERE order_id = ?",
                        (now, order_id),
                    )
                    rec = conn.execute(
                        "SELECT * FROM fulfillment_records WHERE order_id = ?",
                        (order_id,),
                    ).fetchone()
                    result = dict(rec)
            finally:
                conn.close()

            span["attributes"]["queue_status"] = "DONE"
            span["attributes"]["fulfillment_id"] = result["fulfillment_id"]
            self.logger.emit(
                "INFO",
                "fulfillment",
                f"Order {order_id} fulfilled from {warehouse_code}",
                trace_id=active_trace_id,
                span_id=span["span_id"],
                order_id=order_id,
                details={
                    "task_id": task["task_id"],
                    "fulfillment_id": result["fulfillment_id"],
                    "tracking_no": result["tracking_no"],
                    "attempt": attempt,
                },
            )
            return result

    def drain_queue(
        self,
        max_steps: int = 100,
        swallow_errors: bool = True,
    ) -> list[dict]:
        """Process queued fulfillment tasks until empty or max_steps reached."""
        completed: list[dict] = []
        for _ in range(max_steps):
            try:
                rec = self.process_next()
            except FulfillmentError:
                if not swallow_errors:
                    raise
                continue
            if rec is None:
                break
            completed.append(rec)
        return completed

    def run_in_thread(
        self,
        max_steps: int = 100,
        swallow_errors: bool = True,
    ) -> list[dict]:
        """Run drain_queue on a fresh worker thread and wait for completion."""
        results: list[dict] = []
        errors: list[BaseException] = []

        def _target() -> None:
            try:
                results.extend(
                    self.drain_queue(max_steps=max_steps, swallow_errors=swallow_errors)
                )
            except BaseException as exc:  # pragma: no cover - re-raised below
                errors.append(exc)

        thread = threading.Thread(target=_target, name="tradewatch-fulfillment-worker")
        thread.start()
        thread.join(timeout=15.0)
        if errors:
            raise errors[0]
        return results
EOF

cat <<'EOF' > /app/app/pipeline/runner.py
"""Unified 4-hop TradeWatch pipeline orchestrator with trace propagation and HTTP /metrics."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Optional

from app.alerting.slo_rules import SLOEvaluator
from app.db import init_db
from app.models import AlertEvent, FaultConfig, OrderRequest, PipelineResult, SLOConfig
from app.pipeline.fulfillment import FulfillmentStage, FulfillmentWorker
from app.pipeline.intake import IntakeStage
from app.pipeline.inventory import InventoryStage
from app.pipeline.payment import PaymentStage
from app.telemetry.prom_metrics import render_prometheus_metrics
from app.telemetry.redacted_log import StructuredLogger
from app.telemetry.trace_ctx import TraceManager, format_traceparent, get_latest_order_traceparent


class TradeWatchRunner:
    """Coordinates intake -> payment -> inventory -> fulfillment + observability."""

    def __init__(
        self,
        db_path: str,
        clock: Callable[[], float] = time.time,
        log_path: Optional[str] = None,
        slo_config: Optional[SLOConfig] = None,
    ) -> None:
        self.db_path = db_path
        self.clock = clock
        self.log_path = log_path
        self.slo_config = slo_config or SLOConfig()
        init_db(db_path)

        self.logger = StructuredLogger(log_path=log_path, clock=clock)
        self.tracer = TraceManager(db_path=db_path, clock=clock)
        self.intake = IntakeStage(db_path=db_path, clock=clock, logger=self.logger, tracer=self.tracer)
        self.payment = PaymentStage(db_path=db_path, clock=clock, logger=self.logger, tracer=self.tracer)
        self.inventory = InventoryStage(db_path=db_path, clock=clock, logger=self.logger, tracer=self.tracer)
        self.fulfillment = FulfillmentStage(db_path=db_path, clock=clock, logger=self.logger, tracer=self.tracer)
        self.worker = FulfillmentWorker(db_path=db_path, clock=clock, logger=self.logger, tracer=self.tracer)
        self.slo = SLOEvaluator(
            db_path=db_path,
            config=self.slo_config,
            clock=clock,
            logger=self.logger,
        )
        self._http_server: Optional[ThreadingHTTPServer] = None
        self._http_thread: Optional[threading.Thread] = None

    def _stage_traceparent(self, order_id: str, stage: str) -> Optional[str]:
        from app.db import get_connection

        conn = get_connection(self.db_path)
        try:
            row = conn.execute(
                """
                SELECT trace_id, span_id FROM spans
                WHERE order_id = ? AND stage = ?
                ORDER BY end_time DESC, rowid DESC
                LIMIT 1
                """,
                (order_id, stage),
            ).fetchone()
            if row and row["trace_id"] and row["span_id"]:
                return format_traceparent(row["trace_id"], row["span_id"], sampled=True)
        finally:
            conn.close()
        return get_latest_order_traceparent(self.db_path, order_id)

    def process_order(
        self,
        req: OrderRequest,
        fault: Optional[FaultConfig] = None,
        async_worker: bool = False,
        max_attempts: int = 3,
    ) -> PipelineResult:
        """Execute a full 4-hop order with explicit parent traceparent chaining."""
        fault = fault or FaultConfig()
        order = self.intake.create_order(req)
        order_id = order["order_id"]
        trace_id = order.get("trace_id")
        intake_tp = self._stage_traceparent(order_id, "intake")

        payment = self.payment.process_payment(
            order_id=order_id,
            amount_cents=order["amount_cents"],
            card_no=req.payment_card_no,
            fault=fault,
            trace_id=trace_id,
            parent_traceparent=intake_tp,
        )
        if fault.drop_after_payment:
            return PipelineResult(
                order_id=order_id,
                status="DROPPED_AFTER_PAYMENT",
                amount_cents=int(order["amount_cents"]),
                trace_id=trace_id,
                payment_id=payment["payment_id"],
                dropped=True,
            )

        payment_tp = self._stage_traceparent(order_id, "payment")
        reservation = self.inventory.reserve(
            order_id=order_id,
            sku_id=req.sku_id,
            quantity=req.quantity,
            fault=fault,
            trace_id=trace_id,
            parent_traceparent=payment_tp,
        )
        if fault.drop_before_enqueue:
            return PipelineResult(
                order_id=order_id,
                status="DROPPED_BEFORE_ENQUEUE",
                amount_cents=int(order["amount_cents"]),
                trace_id=trace_id,
                payment_id=payment["payment_id"],
                reservation_id=reservation["reservation_id"],
                dropped=True,
            )

        inventory_tp = self._stage_traceparent(order_id, "inventory")
        task = self.fulfillment.enqueue(
            order_id=order_id,
            sku_id=req.sku_id,
            quantity=req.quantity,
            warehouse_code=fault.warehouse_code,
            max_attempts=max_attempts,
            fail_times=fault.fulfillment_fail_times,
            error_message=fault.fulfillment_error_message,
            traceparent=inventory_tp,
        )
        if fault.skip_fulfillment_worker:
            return PipelineResult(
                order_id=order_id,
                status="QUEUED",
                amount_cents=int(order["amount_cents"]),
                trace_id=trace_id,
                payment_id=payment["payment_id"],
                reservation_id=reservation["reservation_id"],
                task_id=task["task_id"],
            )

        if async_worker:
            recs = self.worker.run_in_thread(swallow_errors=True)
        else:
            recs = self.worker.drain_queue(swallow_errors=True)
        matched = next((r for r in recs if r["order_id"] == order_id), None)
        return PipelineResult(
            order_id=order_id,
            status="FULFILLED" if matched else "FULFILLMENT_FAILED",
            amount_cents=int(order["amount_cents"]),
            trace_id=trace_id,
            payment_id=payment["payment_id"],
            reservation_id=reservation["reservation_id"],
            task_id=task["task_id"],
            fulfillment_id=matched["fulfillment_id"] if matched else None,
        )

    def render_metrics(self) -> str:
        """Render Prometheus exposition text metrics for this database."""
        return render_prometheus_metrics(self.db_path)

    def get_logs(self) -> list[str]:
        """Return emitted raw log lines from memory buffer."""
        return list(self.logger.records)

    def evaluate_slo(
        self,
        now: Optional[float] = None,
        window_seconds: Optional[float] = None,
        persist: bool = True,
    ) -> list[AlertEvent]:
        """Evaluate sliding-window SLO alert rules."""
        return self.slo.evaluate(now=now, window_seconds=window_seconds, persist=persist)

    def start_http_server(self, host: str = "127.0.0.1", port: int = 0) -> tuple[str, int]:
        """Start an offline loopback HTTP server serving /health and /metrics."""
        runner = self

        class _Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                if self.path.split("?", 1)[0] == "/metrics":
                    body = runner.render_metrics().encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path.split("?", 1)[0] == "/health":
                    body = json.dumps({"status": "ok"}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                return

        self._http_server = ThreadingHTTPServer((host, port), _Handler)
        bound_host, bound_port = self._http_server.server_address[:2]
        self._http_thread = threading.Thread(
            target=self._http_server.serve_forever,
            daemon=True,
            name="tradewatch-http",
        )
        self._http_thread.start()
        return str(bound_host), int(bound_port)

    def stop_http_server(self) -> None:
        """Stop the local HTTP server if running."""
        if self._http_server is not None:
            self._http_server.shutdown()
            self._http_server.server_close()
            self._http_server = None
        if self._http_thread is not None:
            self._http_thread.join(timeout=5.0)
            self._http_thread = None
EOF

echo "[solve.sh] Reference implementation applied successfully."
