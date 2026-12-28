"""M3 stub: PII-redacted structured JSON logger."""

from __future__ import annotations

import time
from typing import Any, Callable, Optional


def redact_text(text: str) -> str:
    """Redact PII patterns from free-form text (stub)."""
    return text


def redact_payload(obj: Any) -> Any:
    """Recursively redact PII values in dicts/lists/strings (stub)."""
    return obj


class StructuredLogger:
    """v1 minimal no-op logger placeholder."""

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
        line = f"[{level}] {stage}: {message}"
        self.records.append(line)
        return line
