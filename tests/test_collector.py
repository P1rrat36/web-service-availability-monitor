import asyncio
from collections.abc import AsyncGenerator, Iterator
from contextlib import aclosing
from datetime import UTC, datetime
from typing import cast

import pytest

from uptime_monitor.domain.models import CheckResult, CheckStatus, Service
from uptime_monitor.sources.collector import collect_checks

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


class FakeChecker:
    def __init__(self) -> None:
        self.in_flight = 0
        self.max_in_flight = 0

    async def check(self, service: Service) -> CheckResult:
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        await asyncio.sleep(0.001)
        self.in_flight -= 1
        assert service.id is not None
        return CheckResult(
            service_id=service.id, checked_at=NOW, status=CheckStatus.UP, http_status=200
        )


def make_services(count: int) -> list[Service]:
    return [
        Service(id=i, name=f"s{i}", url=f"https://example.com/{i}") for i in range(1, count + 1)
    ]


async def test_all_services_are_checked_with_bounded_concurrency() -> None:
    checker = FakeChecker()
    results = [r async for r in collect_checks(make_services(10), checker, max_concurrency=3)]
    assert sorted(r.service_id for r in results) == list(range(1, 11))
    assert checker.max_in_flight == 3


async def test_input_is_consumed_lazily() -> None:
    consumed = 0

    def source() -> Iterator[Service]:
        nonlocal consumed
        for service in make_services(100):
            consumed += 1
            yield service

    stream = collect_checks(source(), FakeChecker(), max_concurrency=5)
    async with aclosing(cast(AsyncGenerator[CheckResult, None], stream)):
        await anext(stream)
        assert consumed <= 5


async def test_empty_input_yields_nothing() -> None:
    assert [r async for r in collect_checks([], FakeChecker())] == []


async def test_invalid_concurrency_is_rejected() -> None:
    with pytest.raises(ValueError):
        async for _ in collect_checks([], FakeChecker(), max_concurrency=0):
            pass
