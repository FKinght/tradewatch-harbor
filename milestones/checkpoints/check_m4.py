"""Standalone checkpoint for Milestone 4: sliding-window SLO alerting."""

from __future__ import annotations

import sys
import tempfile

from app.db import init_db, seed_sku
from app.models import FaultConfig, OrderRequest
from app.pipeline.runner import TradeWatchRunner


def main() -> int:
    t = [1_735_000_000.0]

    def clock() -> float:
        return t[0]

    with tempfile.TemporaryDirectory() as td:
        db_path = f"{td}/m4.db"
        init_db(db_path)
        seed_sku(db_path, "SKU-M4", "M4 Widget", 1000, 100)
        runner = TradeWatchRunner(db_path=db_path, clock=clock)
        for i in range(10):
            runner.process_order(
                OrderRequest(order_id=f"ORD-CK-H-{i}", buyer_id="B", sku_id="SKU-M4", quantity=1)
            )
        assert runner.evaluate_slo(now=t[0]) == []

        drop = runner.process_order(
            OrderRequest(order_id="ORD-CK-DROP", buyer_id="B", sku_id="SKU-M4", quantity=1),
            fault=FaultConfig(drop_after_payment=True),
        )
        alerts = runner.evaluate_slo(now=t[0])
        names = {a.alert_name for a in alerts}
        assert "silent_dropped_order_detected" in names
        sd = next(a for a in alerts if a.alert_name == "silent_dropped_order_detected")
        assert drop.trace_id in sd.sample_trace_ids
        assert "ORD-CK-DROP" in sd.sample_order_ids
    print("CHECKPOINT_M4_PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
