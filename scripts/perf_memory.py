import asyncio
import time
import tracemalloc
from collections.abc import Awaitable, Callable, Iterator
from datetime import UTC, datetime

from uptime_monitor.domain.models import CheckResult, CheckStatus, Service
from uptime_monitor.sources.collector import collect_checks

NOW = datetime(2026, 1, 1, tzinfo=UTC)
CONCURRENCY = 50


class FakeChecker:
    async def check(self, service: Service) -> CheckResult:
        await asyncio.sleep(0)
        assert service.id is not None
        return CheckResult(
            service_id=service.id,
            checked_at=NOW,
            status=CheckStatus.UP,
            http_status=200,
            latency_ms=1.0,
        )


def generate(count: int) -> Iterator[Service]:
    for i in range(1, count + 1):
        yield Service(id=i, name=f"svc-{i}", url=f"https://svc-{i}.example.com/health")


async def eager(count: int) -> int:
    checker = FakeChecker()
    services = list(generate(count))
    results = await asyncio.gather(*(checker.check(s) for s in services))
    return len(results)


async def lazy(count: int) -> int:
    done = 0
    async for _ in collect_checks(generate(count), FakeChecker(), max_concurrency=CONCURRENCY):
        done += 1
    return done


def measure(label: str, count: int, run: Callable[[int], Awaitable[int]]) -> None:
    tracemalloc.start()
    started = time.perf_counter()
    done = asyncio.run(run(count))  # type: ignore[arg-type]
    elapsed = time.perf_counter() - started
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print(
        f"{label:<8} n={count:<7} peak={peak / 1024 / 1024:8.2f} MiB   "
        f"time={elapsed:6.2f} s   done={done}"
    )


def main() -> None:
    for count in (1_000, 10_000, 50_000):
        measure("eager", count, eager)
        measure("lazy", count, lazy)


if __name__ == "__main__":
    main()
