"""Standalone checkpoint for Milestone 3: zero-PII structured JSON logging."""

from __future__ import annotations

import json
import sys
import tempfile

from app.db import init_db, seed_sku
from app.models import OrderRequest
from app.pipeline.runner import TradeWatchRunner
from app.telemetry.redacted_log import redact_text


def main() -> int:
    for sample in ("+86 139-0000-1234", "4111-1111-1111-1111", "11010119900101001X", "buyer001@example.invalid"):
        out = redact_text(sample)
        assert sample not in out, f"leak: {sample}"
    with tempfile.TemporaryDirectory() as td:
        db_path = f"{td}/m3.db"
        init_db(db_path)
        seed_sku(db_path, "SKU-M3", "M3 Widget", 1500, 5)
        runner = TradeWatchRunner(db_path=db_path)
        runner.process_order(
            OrderRequest(
                order_id="ORD-CK-M3",
                buyer_id="B1",
                sku_id="SKU-M3",
                quantity=1,
                buyer_phone="+86-18600005678",
                buyer_email="buyer001@example.invalid",
                buyer_address="北京市海淀区测试路 88 号 1 号楼 101 室",
                buyer_id_card="31010119920202002x",
                payment_card_no="6222020000000000001",
            )
        )
        logs = runner.get_logs()
        assert len(logs) >= 4
        for line in logs:
            obj = json.loads(line)
            assert obj["trace_id"] is not None
            for leak in ("18600005678", "6222020000000000001", "31010119920202002x", "buyer001@example.invalid"):
                assert leak not in line
    print("CHECKPOINT_M3_PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
