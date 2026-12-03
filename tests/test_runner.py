import asyncio
from datetime import UTC, datetime

from sqlalchemy.orm import Session, sessionmaker

from uptime_monitor.domain.models import CheckResult, CheckStatus, Service
from uptime_monitor.services.cycle import CycleStats
from uptime_monitor.services.monitoring import MonitoringService
from uptime_monitor.services.runner import run_forever


class FlakyChecker:
    """Fails the first cycle, works afterwards."""

    def __init__(self) -> None:
        self.calls = 0

    async def check(self, service: Service) -> CheckResult:
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("boom")
        assert service.id is not None
        return CheckResult(
            service_id=service.id,
            checked_at=datetime.now(UTC),
            status=CheckStatus.UP,
            http_status=200,
        )


async def test_failed_cycle_does_not_stop_the_runner(
    session_factory: sessionmaker[Session], service_id: int
) -> None:
    checker = FlakyChecker()
    stop = asyncio.Event()
    finished: list[CycleStats] = []

    def on_cycle(stats: CycleStats) -> None:
        finished.append(stats)
        stop.set()

    await asyncio.wait_for(
        run_forever(
            MonitoringService(session_factory),
            checker,
            poll_seconds=0.01,
            stop=stop,
            on_cycle=on_cycle,
        ),
        timeout=10,
    )

    assert checker.calls == 2
    assert len(finished) == 1
    assert finished[0].up == 1
