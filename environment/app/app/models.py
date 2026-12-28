"""Canonical data models and domain exceptions for TradeWatch."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional


class ValidationError(ValueError):
    """Raised when an incoming order request violates business validation."""


class PaymentError(RuntimeError):
    """Raised when payment authorization or callback processing fails."""


class InsufficientStockError(RuntimeError):
    """Raised when SKU available stock cannot satisfy an order reservation."""


class FulfillmentError(RuntimeError):
    """Raised when an asynchronous fulfillment task fails during execution."""


@dataclass(frozen=True)
class OrderRequest:
    """Input payload for a single 4-hop e-commerce order."""

    order_id: str
    buyer_id: str
    sku_id: str
    quantity: int
    buyer_phone: str = ""
    buyer_email: str = ""
    buyer_address: str = ""
    buyer_id_card: str = ""
    payment_card_no: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class FaultConfig:
    """Deterministic fault injection hooks for pipeline testing and SLO drills."""

    payment_fail: bool = False
    payment_extra_latency_ms: float = 0.0
    allow_oversell: bool = False
    drop_after_payment: bool = False
    drop_before_enqueue: bool = False
    skip_fulfillment_worker: bool = False
    fulfillment_fail_times: int = 0
    fulfillment_error_message: str = "warehouse dispatch failure"
    warehouse_code: str = "WH-EAST-01"


@dataclass(frozen=True)
class SLOConfig:
    """Sliding-window SLI/SLO evaluation thresholds."""

    window_seconds: float = 300.0
    payment_p99_threshold_ms: float = 500.0
    payment_p99_min_samples: int = 5
    fulfillment_backlog_threshold: int = 10
    fulfillment_dead_letter_threshold: int = 3
    silent_dropped_threshold: int = 1
    inventory_oversell_threshold: int = 1


@dataclass(frozen=True)
class SpanRecord:
    """Persisted distributed tracing span."""

    span_id: str
    trace_id: str
    parent_span_id: Optional[str]
    order_id: Optional[str]
    stage: str
    name: str
    status: str
    start_time: float
    end_time: float
    duration_ms: float
    attributes: dict[str, Any] = field(default_factory=dict)
    error_type: Optional[str] = None
    error_message: Optional[str] = None


@dataclass(frozen=True)
class AlertEvent:
    """Persisted SLO alert event bound to real trace and order evidence."""

    alert_id: str
    alert_name: str
    severity: str
    observed_value: float
    threshold: float
    window_start: float
    window_end: float
    sample_trace_ids: list[str]
    sample_order_ids: list[str]
    summary: str
    created_at: float


@dataclass
class PipelineResult:
    """Summary returned by TradeWatchRunner.process_order()."""

    order_id: str
    status: str
    amount_cents: int
    trace_id: Optional[str] = None
    payment_id: Optional[str] = None
    reservation_id: Optional[str] = None
    task_id: Optional[str] = None
    fulfillment_id: Optional[str] = None
    dropped: bool = False
