"""Hop 3: SKU inventory reservation and oversell fault injection hook."""

from __future__ import annotations

import time
import uuid
from typing import Callable, Optional

from app.db import get_connection
from app.models import FaultConfig, InsufficientStockError


class InventoryStage:
    """Reserves SKU inventory idempotently by order_id."""

    def __init__(
        self,
        db_path: str,
        clock: Callable[[], float] = time.time,
        **_: object,
    ) -> None:
        self.db_path = db_path
        self.clock = clock

    def reserve(
        self,
        order_id: str,
        sku_id: str,
        quantity: int,
        fault: Optional[FaultConfig] = None,
        trace_id: Optional[str] = None,
    ) -> dict:
        """Reserve SKU stock for an order. allow_oversell simulates stock guard bypass."""
        fault = fault or FaultConfig()
        now = float(self.clock())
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
                    (reservation_id, order_id, sku_id, int(quantity), trace_id, now),
                )
                conn.execute(
                    "UPDATE orders SET status = 'INVENTORY_RESERVED', updated_at = ? WHERE order_id = ?",
                    (now, order_id),
                )
                row = conn.execute(
                    "SELECT * FROM inventory_reservations WHERE order_id = ?",
                    (order_id,),
                ).fetchone()
                return dict(row)
        finally:
            conn.close()
