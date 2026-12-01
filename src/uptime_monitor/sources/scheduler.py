from collections.abc import Iterable, Iterator, Mapping
from datetime import datetime, timedelta

from uptime_monitor.domain.models import Service


def iter_due_services(
    services: Iterable[Service],
    last_checked: Mapping[int, datetime],
    now: datetime,
) -> Iterator[Service]:
    for service in services:
        if service.id is None:
            continue
        last = last_checked.get(service.id)
        if last is None or now - last >= timedelta(seconds=service.interval_seconds):
            yield service
