from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker

from uptime_monitor.domain.models import CheckResult, CheckStatus
from uptime_monitor.services.monitoring import MonitoringService
from uptime_monitor.services.reports import ReportService

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def record_series(factory: sessionmaker[Session], service_id: int) -> None:
    monitoring = MonitoringService(factory)
    statuses = [CheckStatus.DOWN] * 3 + [CheckStatus.UP] + [CheckStatus.DOWN] * 3
    for minute, status in enumerate(statuses):
        up = status is CheckStatus.UP
        monitoring.record_check(
            CheckResult(
                service_id=service_id,
                checked_at=NOW + timedelta(minutes=minute),
                status=status,
                http_status=200 if up else None,
                latency_ms=100.0 if up else None,
            )
        )


def test_report_aggregates_checks_and_incidents(
    session_factory: sessionmaker[Session], service_id: int
) -> None:
    record_series(session_factory, service_id)

    reports = ReportService(session_factory).build(
        since=NOW - timedelta(hours=1), until=NOW + timedelta(hours=1), limit=10
    )

    assert len(reports) == 1
    report = reports[0]
    assert (report.total_checks, report.failed_checks) == (7, 6)
    assert report.uptime_percent == 14.29
    assert report.avg_latency_ms == 100.0
    assert report.p95_latency_ms == 100.0
    assert (report.incidents_in_period, report.open_incidents) == (2, 1)


def test_service_without_checks_in_period_has_no_uptime(
    session_factory: sessionmaker[Session], service_id: int
) -> None:
    record_series(session_factory, service_id)

    reports = ReportService(session_factory).build(
        since=NOW + timedelta(days=1), until=NOW + timedelta(days=2), limit=10
    )

    assert len(reports) == 1
    assert reports[0].total_checks == 0
    assert reports[0].uptime_percent is None
