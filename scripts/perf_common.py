from datetime import datetime, timedelta

from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url

from uptime_monitor.config import get_settings
from uptime_monitor.domain.models import CheckResult, CheckStatus
from uptime_monitor.storage.database import create_db_engine


def bench_engine() -> Engine:
    url = get_settings().database_url
    database = make_url(url).database
    if database is None or not database.endswith("_bench"):
        raise SystemExit(
            "refusing to run: DATABASE_URL must point to a database ending with _bench"
        )
    return create_db_engine(url)


def make_results(service_ids: list[int], count: int, start: datetime) -> list[CheckResult]:
    """Unique (service, timestamp) pairs, spread round-robin over the given services."""
    return [
        CheckResult(
            service_id=service_ids[i % len(service_ids)],
            checked_at=start + timedelta(seconds=i),
            status=CheckStatus.UP,
            http_status=200,
            latency_ms=100.0,
        )
        for i in range(count)
    ]


def delete_future_checks(engine: Engine) -> None:
    """Benchmarks insert checks dated in the future, so they are easy to clean up."""
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM checks WHERE checked_at > now()"))
