"""Hop 4: Persistent SQLite asynchronous fulfillment queue and worker."""

from __future__ import annotations

import json
import threading
import time
import uuid
from typing import Any, Callable, Optional

from app.db import get_connection
from app.models import FaultConfig, FulfillmentError


class FulfillmentStage:
    """Enqueues asynchronous fulfillment tasks into SQLite."""

    def __init__(
        self,
        db_path: str,
        clock: Callable[[], float] = time.time,
        **_: object,
    ) -> None:
        self.db_path = db_path
        self.clock = clock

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
    ) -> dict:
        """Persist a PENDING fulfillment task and return its row dictionary."""
        now = float(self.clock())
        task_id = f"task-{uuid.uuid4().hex[:12]}"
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
    """Consumes PENDING fulfillment tasks with retry and dead-letter handling."""

    def __init__(
        self,
        db_path: str,
        clock: Callable[[], float] = time.time,
        **_: object,
    ) -> None:
        self.db_path = db_path
        self.clock = clock

    def process_next(
        self,
        fault: Optional[FaultConfig] = None,
    ) -> Optional[dict]:
        """Claim and process a single PENDING fulfillment task, or return None."""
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
        now = float(self.clock())

        if attempt <= fail_times:
            new_status = "DEAD_LETTER" if attempt >= max_attempts else "PENDING"
            conn = get_connection(self.db_path)
            try:
                with conn:
                    conn.execute(
                        """
                        UPDATE fulfillment_queue
                        SET status = ?, last_error = ?, updated_at = ?
                        WHERE task_id = ?
                        """,
                        (new_status, err_msg, now, task["task_id"]),
                    )
                    if new_status == "DEAD_LETTER":
                        conn.execute(
                            "UPDATE orders SET status = 'FULFILLMENT_FAILED', updated_at = ? WHERE order_id = ?",
                            (now, order_id),
                        )
            finally:
                conn.close()
            raise FulfillmentError(f"attempt {attempt}/{max_attempts} failed: {err_msg}")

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
                    ) VALUES (?, ?, ?, ?, ?, 'FULFILLED', NULL, ?)
                    """,
                    (fulfillment_id, order_id, task["task_id"], warehouse_code, tracking_no, now),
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
                return dict(rec)
        finally:
            conn.close()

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
