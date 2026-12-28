"""Standalone checkpoint for Milestone 2: Prometheus RED & consistency metrics."""

from __future__ import annotations

import sys
import tempfile

from app.db import init_db, seed_sku
from app.models import FaultConfig, OrderRequest
from app.pipeline.runner import TradeWatchRunner


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        db_path = f"{td}/m2.db"
        init_db(db_path)
        seed_sku(db_path, "SKU-M2", "M2 Widget", 2500, 2)
        runner = TradeWatchRunner(db_path=db_path)
        runner.process_order(
            OrderRequest(order_id="ORD-CK-M2-1", buyer_id="B1", sku_id="SKU-M2", quantity=1)
        )
        runner.process_order(
            OrderRequest(order_id="ORD-CK-M2-DROP", buyer_id="B2", sku_id="SKU-M2", quantity=1),
            fault=FaultConfig(drop_after_payment=True),
        )
        runner.process_order(
            OrderRequest(order_id="ORD-CK-M2-OV", buyer_id="B3", sku_id="SKU-M2", quantity=2),
            fault=FaultConfig(allow_oversell=True),
        )
        text = runner.render_metrics()
        assert "tradewatch_paid_gmv_cents_total 10000" in text
        assert "tradewatch_silent_dropped_orders_total 1" in text
        assert "tradewatch_inventory_oversell_anomalies_total 1" in text
        assert "tradewatch_stage_duration_ms_bucket" in text
        assert 'le="+Inf"' in text
    print("CHECKPOINT_M2_PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
