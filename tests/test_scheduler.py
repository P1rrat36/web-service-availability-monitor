from datetime import UTC, datetime, timedelta

from uptime_monitor.domain.models import Service
from uptime_monitor.sources.scheduler import iter_due_services

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def test_due_services_selection() -> None:
    never = Service(id=1, name="never", url="https://a.example", interval_seconds=60)
    overdue = Service(id=2, name="overdue", url="https://b.example", interval_seconds=60)
    fresh = Service(id=3, name="fresh", url="https://c.example", interval_seconds=60)
    unsaved = Service(name="unsaved", url="https://d.example")
    last = {2: NOW - timedelta(seconds=60), 3: NOW - timedelta(seconds=10)}

    due = list(iter_due_services([never, overdue, fresh, unsaved], last, NOW))

    assert due == [never, overdue]
