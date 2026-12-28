"""Standalone checkpoint for Milestone 1: 4-hop async trace propagation."""

from __future__ import annotations

import json
import sys
import tempfile

from app.db import get_connection, init_db, seed_sku
from app.models import OrderRequest
from app.pipeline.runner import TradeWatchRunner
from app.telemetry.trace_ctx import get_trace_tree, parse_traceparent


def main() -> int:
    with tempfile.TemporaryDirectory() as td:
        db_path = f"{td}/m1.db"
        init_db(db_path)
        seed_sku(db_path, "SKU-M1", "M1 Widget", 1000, 10)
        runner = TradeWatchRunner(db_path=db_path)
        res = runner.process_order(
            OrderRequest(order_id="ORD-CK-M1", buyer_id="B1", sku_id="SKU-M1", quantity=1),
            async_worker=True,
        )
        assert res.status == "FULFILLED"
        assert res.trace_id is not None
        conn = get_connection(db_path)
        try:
            q = json.loads(
                conn.execute(
                    "SELECT payload_json FROM fulfillment_queue WHERE order_id='ORD-CK-M1'"
                ).fetchone()["payload_json"]
            )
            parsed = parse_traceparent(q.get("traceparent"))
            assert parsed is not None and parsed[0] == res.trace_id
        finally:
            conn.close()
        tree = get_trace_tree(db_path, res.trace_id)
        assert tree["root"] is not None and tree["root"]["stage"] == "intake"
        assert len(tree["orphans"]) == 0
        stages = {s["stage"] for s in tree["spans"]}
        assert {"intake", "payment", "inventory", "fulfillment"}.issubset(stages)
    print("CHECKPOINT_M1_PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
