import asyncio
from dataclasses import dataclass
from datetime import datetime

from uptime_monitor.domain.errors import NotFoundError
from uptime_monitor.domain.models import CheckStatus
from uptime_monitor.domain.rules import IncidentAction
from uptime_monitor.services.monitoring import CheckOutcome, MonitoringService
from uptime_monitor.sources.collector import Checker, collect_checks


@dataclass(slots=True)
class CycleStats:
    checked: int = 0
    up: int = 0
    down: int = 0
    duplicates: int = 0
    skipped: int = 0
    incidents_opened: int = 0
    incidents_closed: int = 0

    def add(self, outcome: CheckOutcome) -> None:
        self.checked += 1
        if outcome.duplicate:
            self.duplicates += 1
            return
        if outcome.check.status is CheckStatus.UP:
            self.up += 1
        else:
            self.down += 1
        if outcome.action is IncidentAction.OPEN:
            self.incidents_opened += 1
        elif outcome.action is IncidentAction.CLOSE:
            self.incidents_closed += 1


async def run_cycle(
    monitoring: MonitoringService,
    checker: Checker,
    *,
    now: datetime,
    max_concurrency: int = 20,
) -> CycleStats:
    due = await asyncio.to_thread(monitoring.list_due_services, now)
    stats = CycleStats()
    async for result in collect_checks(due, checker, max_concurrency=max_concurrency):
        try:
            outcome = await asyncio.to_thread(monitoring.record_check, result)
        except NotFoundError:
            stats.skipped += 1
            continue
        stats.add(outcome)
    return stats
