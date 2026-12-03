import argparse
import cProfile
import io
import pstats
from datetime import UTC, datetime, timedelta

from perf_common import bench_engine, delete_future_checks, make_results
from sqlalchemy import event, text

from uptime_monitor.services.monitoring import MonitoringService
from uptime_monitor.storage.database import create_session_factory


def main() -> None:
    parser = argparse.ArgumentParser(description="Profile MonitoringService.record_check.")
    parser.add_argument("--calls", type=int, default=500)
    parser.add_argument("--top", type=int, default=25)
    args = parser.parse_args()

    engine = bench_engine()
    statements = 0

    @event.listens_for(engine, "before_cursor_execute")
    def count_statement(*_: object) -> None:
        nonlocal statements
        statements += 1

    monitoring = MonitoringService(create_session_factory(engine))
    with engine.connect() as conn:
        ids = conn.execute(text("SELECT id FROM services ORDER BY id LIMIT 200")).scalars().all()
    results = make_results(ids, args.calls, datetime.now(UTC) + timedelta(days=1))

    monitoring.record_check(results[0])  # warm-up: connection and statement caches
    statements = 0
    profiler = cProfile.Profile()
    profiler.enable()
    for result in results[1:]:
        monitoring.record_check(result)
    profiler.disable()
    delete_future_checks(engine)

    print(f"SQL statements per record_check: {statements / (len(results) - 1):.1f}\n")
    for sort in ("cumulative", "tottime"):
        stream = io.StringIO()
        pstats.Stats(profiler, stream=stream).strip_dirs().sort_stats(sort).print_stats(args.top)
        print(f"### sorted by {sort}\n{stream.getvalue()}")


if __name__ == "__main__":
    main()
