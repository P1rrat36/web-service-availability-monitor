import asyncio
import contextlib
import logging
from collections.abc import Callable
from datetime import UTC, datetime

from uptime_monitor.services.cycle import CycleStats, run_cycle
from uptime_monitor.services.monitoring import MonitoringService
from uptime_monitor.sources.collector import Checker

logger = logging.getLogger(__name__)

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(UTC)


async def run_forever(
    monitoring: MonitoringService,
    checker: Checker,
    *,
    poll_seconds: float,
    stop: asyncio.Event,
    max_concurrency: int = 20,
    clock: Clock = _utc_now,
    on_cycle: Callable[[CycleStats], None] | None = None,
) -> None:
    """Run collection cycles until `stop` is set. A failed cycle is logged, not fatal."""
    while not stop.is_set():
        try:
            stats = await run_cycle(
                monitoring, checker, now=clock(), max_concurrency=max_concurrency
            )
        except Exception:
            logger.exception("collection cycle failed")
        else:
            if on_cycle is not None:
                on_cycle(stats)
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=poll_seconds)
