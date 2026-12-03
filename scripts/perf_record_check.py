import argparse
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from perf_common import bench_engine, delete_future_checks, make_results
from sqlalchemy import text

from uptime_monitor.domain.models import CheckResult
from uptime_monitor.services.monitoring import MonitoringService
from uptime_monitor.storage.database import create_session_factory


def timed_call(monitoring: MonitoringService, result: CheckResult) -> float:
    started = time.perf_counter()
    monitoring.record_check(result)
    return (time.perf_counter() - started) * 1000


def scenario(
    name: str, monitoring: MonitoringService, results: list[CheckResult], workers: int
) -> None:
    wall_started = time.perf_counter()
    if workers == 1:
        durations = [timed_call(monitoring, r) for r in results]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            durations = list(pool.map(lambda r: timed_call(monitoring, r), results))
    wall = time.perf_counter() - wall_started

    durations.sort()
    p50 = durations[len(durations) // 2]
    p95 = durations[int(0.95 * (len(durations) - 1))]
    print(
        f"{name:<36} {len(results) / wall:>8.0f} ops/s   "
        f"p50={p50:6.2f} ms  p95={p95:6.2f} ms  max={durations[-1]:7.2f} ms"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark MonitoringService.record_check.")
    parser.add_argument("--calls", type=int, default=2000)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()

    engine = bench_engine()
    monitoring = MonitoringService(create_session_factory(engine))
    with engine.connect() as conn:
        ids = conn.execute(text("SELECT id FROM services ORDER BY id LIMIT 1000")).scalars().all()

    base = datetime.now(UTC) + timedelta(days=1)
    try:
        scenario("warm-up", monitoring, make_results(ids, 100, base), 1)
        scenario(
            "sequential, distinct services",
            monitoring,
            make_results(ids, args.calls, base + timedelta(hours=1)),
            1,
        )
        scenario(
            f"{args.workers} threads, distinct services",
            monitoring,
            make_results(ids, args.calls, base + timedelta(hours=2)),
            args.workers,
        )
        scenario(
            f"{args.workers} threads, one service (row lock)",
            monitoring,
            make_results(ids[:1], args.calls, base + timedelta(hours=3)),
            args.workers,
        )
    finally:
        delete_future_checks(engine)


if __name__ == "__main__":
    main()
