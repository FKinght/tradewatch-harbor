"""Unified 4-hop TradeWatch pipeline orchestrator and offline HTTP metrics server."""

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
        self.intake = IntakeStage(db_path=db_path, clock=clock, logger=self.logger)
        self.payment = PaymentStage(db_path=db_path, clock=clock, logger=self.logger)
        self.inventory = InventoryStage(db_path=db_path, clock=clock, logger=self.logger)
        self.fulfillment = FulfillmentStage(db_path=db_path, clock=clock, logger=self.logger)
        self.worker = FulfillmentWorker(db_path=db_path, clock=clock, logger=self.logger)
        self.slo = SLOEvaluator(
            db_path=db_path,
            config=self.slo_config,
            clock=clock,
            logger=self.logger,
        )
        self._http_server: Optional[ThreadingHTTPServer] = None
        self._http_thread: Optional[threading.Thread] = None

    def process_order(
        self,
        req: OrderRequest,
        fault: Optional[FaultConfig] = None,
        async_worker: bool = False,
        max_attempts: int = 3,
    ) -> PipelineResult:
        """Execute a full 4-hop order with optional fault injection."""
        fault = fault or FaultConfig()
        order = self.intake.create_order(req)
        payment = self.payment.process_payment(
            order_id=order["order_id"],
            amount_cents=order["amount_cents"],
            card_no=req.payment_card_no,
            fault=fault,
        )
        if fault.drop_after_payment:
            return PipelineResult(
                order_id=order["order_id"],
                status="DROPPED_AFTER_PAYMENT",
                amount_cents=int(order["amount_cents"]),
                trace_id=order.get("trace_id"),
                payment_id=payment["payment_id"],
                dropped=True,
            )

        reservation = self.inventory.reserve(
            order_id=order["order_id"],
            sku_id=req.sku_id,
            quantity=req.quantity,
            fault=fault,
        )
        if fault.drop_before_enqueue:
            return PipelineResult(
                order_id=order["order_id"],
                status="DROPPED_BEFORE_ENQUEUE",
                amount_cents=int(order["amount_cents"]),
                trace_id=order.get("trace_id"),
                payment_id=payment["payment_id"],
                reservation_id=reservation["reservation_id"],
                dropped=True,
            )

        task = self.fulfillment.enqueue(
            order_id=order["order_id"],
            sku_id=req.sku_id,
            quantity=req.quantity,
            warehouse_code=fault.warehouse_code,
            max_attempts=max_attempts,
            fail_times=fault.fulfillment_fail_times,
            error_message=fault.fulfillment_error_message,
        )
        if fault.skip_fulfillment_worker:
            return PipelineResult(
                order_id=order["order_id"],
                status="QUEUED",
                amount_cents=int(order["amount_cents"]),
                trace_id=order.get("trace_id"),
                payment_id=payment["payment_id"],
                reservation_id=reservation["reservation_id"],
                task_id=task["task_id"],
            )

        if async_worker:
            recs = self.worker.run_in_thread(swallow_errors=True)
        else:
            recs = self.worker.drain_queue(swallow_errors=True)
        matched = next((r for r in recs if r["order_id"] == order["order_id"]), None)
        return PipelineResult(
            order_id=order["order_id"],
            status="FULFILLED" if matched else "FULFILLMENT_FAILED",
            amount_cents=int(order["amount_cents"]),
            trace_id=order.get("trace_id"),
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
