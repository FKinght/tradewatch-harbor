"""Hop 2: Idempotent payment callback processing."""

from __future__ import annotations

import time
import uuid
from typing import Callable, Optional

from app.db import get_connection
from app.models import FaultConfig, PaymentError


class PaymentStage:
    """Handles payment callbacks idempotently and updates order GMV status."""

    def __init__(
        self,
        db_path: str,
        clock: Callable[[], float] = time.time,
        **_: object,
    ) -> None:
        self.db_path = db_path
        self.clock = clock

    def process_payment(
        self,
        order_id: str,
        amount_cents: int,
        card_no: str = "",
        fault: Optional[FaultConfig] = None,
        provider_ref: Optional[str] = None,
        trace_id: Optional[str] = None,
    ) -> dict:
        """Record a payment callback idempotently by order_id."""
        fault = fault or FaultConfig()
        t0 = time.perf_counter()
        now = float(self.clock())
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
                            (elapsed_ms, now, trace_id, order_id),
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
                                trace_id,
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
                        trace_id,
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
                return dict(row)
        finally:
            conn.close()
