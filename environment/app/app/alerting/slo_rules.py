"""M4 stub: sliding-window SLI/SLO alerting evaluator."""

from __future__ import annotations

import time
from typing import Any, Callable, Optional

from app.models import AlertEvent, SLOConfig


class SLOEvaluator:
    """v1 no-op SLO evaluator placeholder."""

    def __init__(
        self,
        db_path: str,
        config: Optional[SLOConfig] = None,
        clock: Callable[[], float] = time.time,
        logger: Any = None,
    ) -> None:
        self.db_path = db_path
        self.config = config or SLOConfig()
        self.clock = clock
        self.logger = logger

    def evaluate(
        self,
        now: Optional[float] = None,
        window_seconds: Optional[float] = None,
        persist: bool = True,
    ) -> list[AlertEvent]:
        """Evaluate SLO alert rules (stub)."""
        return []
