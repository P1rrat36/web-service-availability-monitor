import asyncio
from collections.abc import AsyncIterator, Iterable
from typing import Protocol

from uptime_monitor.domain.models import CheckResult, Service


class Checker(Protocol):
    async def check(self, service: Service) -> CheckResult: ...


async def collect_checks(
    services: Iterable[Service],
    checker: Checker,
    *,
    max_concurrency: int = 20,
) -> AsyncIterator[CheckResult]:
    """Run checks concurrently and yield results as soon as they are ready."""
    if max_concurrency < 1:
        raise ValueError("max_concurrency must be >= 1")

    source = iter(services)
    pending: set[asyncio.Task[CheckResult]] = set()
    exhausted = False
    try:
        while True:
            while not exhausted and len(pending) < max_concurrency:
                service = next(source, None)
                if service is None:
                    exhausted = True
                    break
                pending.add(asyncio.create_task(checker.check(service)))
            if not pending:
                return
            done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                yield task.result()
    finally:
        for task in pending:
            task.cancel()
