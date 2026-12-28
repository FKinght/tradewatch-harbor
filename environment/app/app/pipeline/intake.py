"""Hop 1: Order intake validation and creation."""

from __future__ import annotations

import time
from typing import Callable, Optional

from app.db import get_connection
from app.models import OrderRequest, ValidationError


class IntakeStage:
    """Validates incoming order requests and persists CREATED orders."""

    def __init__(
        self,
        db_path: str,
        clock: Callable[[], float] = time.time,
        **_: object,
    ) -> None:
        self.db_path = db_path
        self.clock = clock

    def create_order(self, req: OrderRequest, trace_id: Optional[str] = None) -> dict:
        """Validate request fields, compute integer-cent total, and write orders row."""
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
                        trace_id,
                        now,
                        now,
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM orders WHERE order_id = ?",
                    (req.order_id,),
                ).fetchone()
                return dict(row)
        finally:
            conn.close()
