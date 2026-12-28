"""M1 stub: distributed tracing context propagation."""

from __future__ import annotations

import uuid
from contextlib import contextmanager
from typing import Any, Iterator, Optional


def new_trace_id() -> str:
    return uuid.uuid4().hex


def new_span_id() -> str:
    return uuid.uuid4().hex[:16]


def format_traceparent(trace_id: str, span_id: str, sampled: bool = True) -> str:
    """Format a W3C traceparent header (stub)."""
    return ""


def parse_traceparent(header: Optional[str]) -> Optional[tuple[str, str]]:
    """Parse a W3C traceparent header (stub)."""
    return None


def get_current_context() -> Optional[dict[str, Optional[str]]]:
    """Return active trace context (stub)."""
    return None


class TraceManager:
    """v1 no-op trace manager placeholder."""

    def __init__(self, db_path: str, clock: Any = None) -> None:
        self.db_path = db_path
        self.clock = clock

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
        yield {
            "trace_id": None,
            "span_id": None,
            "parent_span_id": None,
            "stage": stage,
            "name": name,
            "order_id": order_id,
            "attributes": dict(attributes or {}),
        }


def get_trace_tree(db_path: str, trace_id: str) -> dict[str, Any]:
    """Load persisted span tree for trace_id (stub)."""
    return {"trace_id": trace_id, "root": None, "spans": [], "orphans": []}
