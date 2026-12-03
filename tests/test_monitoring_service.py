from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from uptime_monitor.domain.errors import NotFoundError
from uptime_monitor.domain.models import CheckResult, CheckStatus, Role, Service
from uptime_monitor.domain.rules import IncidentAction
from uptime_monitor.services.cycle import run_cycle
from uptime_monitor.services.monitoring import MonitoringService
from uptime_monitor.storage.database import transaction
from uptime_monitor.storage.models import CheckModel, IncidentModel, UserModel
from uptime_monitor.storage.repositories import IncidentRepository, ServiceRepository

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
UP, DOWN = CheckStatus.UP, CheckStatus.DOWN


@pytest.fixture
def service_id(session_factory: sessionmaker[Session]) -> int:
    with transaction(session_factory) as session:
        owner = UserModel(email="owner@example.com", password_hash="x", role=Role.OWNER)
        session.add(owner)
        session.flush()
        saved = ServiceRepository(session).add(
            Service(name="API", url="https://example.com/health", failure_threshold=3),
            owner_id=owner.id,
        )
    assert saved.id is not None
    return saved.id


def make_result(service_id: int, minute: int, status: CheckStatus) -> CheckResult:
    return CheckResult(
        service_id=service_id,
        checked_at=NOW + timedelta(minutes=minute),
        status=status,
        http_status=200 if status is UP else None,
    )


def count(factory: sessionmaker[Session], model: type[DeclarativeBase]) -> int:
    with transaction(factory) as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


def test_incident_opens_after_threshold_and_closes_on_recovery(
    session_factory: sessionmaker[Session], service_id: int
) -> None:
    monitoring = MonitoringService(session_factory)
    statuses = [DOWN, DOWN, DOWN, DOWN, UP]

    actions = [
        monitoring.record_check(make_result(service_id, minute, status)).action
        for minute, status in enumerate(statuses)
    ]

    assert actions == [
        IncidentAction.NONE,
        IncidentAction.NONE,
        IncidentAction.OPEN,
        IncidentAction.NONE,
        IncidentAction.CLOSE,
    ]
    with transaction(session_factory) as session:
        assert IncidentRepository(session).get_open(service_id) is None
        incident = session.scalars(select(IncidentModel)).one()
        assert incident.opened_at == NOW + timedelta(minutes=2)
        assert incident.closed_at == NOW + timedelta(minutes=4)


def test_duplicate_delivery_is_idempotent(
    session_factory: sessionmaker[Session], service_id: int
) -> None:
    monitoring = MonitoringService(session_factory)
    results = [make_result(service_id, minute, DOWN) for minute in range(3)]
    for result in results:
        monitoring.record_check(result)

    replay = monitoring.record_check(results[2])

    assert replay.duplicate is True
    assert replay.action is IncidentAction.NONE
    assert count(session_factory, IncidentModel) == 1
    assert count(session_factory, CheckModel) == 3


def test_unknown_service_is_rejected(session_factory: sessionmaker[Session]) -> None:
    with pytest.raises(NotFoundError):
        MonitoringService(session_factory).record_check(make_result(999_999, 0, DOWN))


def test_concurrent_failures_open_exactly_one_incident(
    session_factory: sessionmaker[Session], service_id: int
) -> None:
    monitoring = MonitoringService(session_factory)
    results = [make_result(service_id, minute, DOWN) for minute in range(8)]

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(monitoring.record_check, results))

    assert sum(o.action is IncidentAction.OPEN for o in outcomes) == 1
    assert count(session_factory, IncidentModel) == 1
    assert count(session_factory, CheckModel) == 8


class DownChecker:
    def __init__(self, at: datetime) -> None:
        self._at = at

    async def check(self, service: Service) -> CheckResult:
        assert service.id is not None
        return CheckResult(service_id=service.id, checked_at=self._at, status=DOWN, error="timeout")


async def test_cycle_opens_incident_and_skips_services_that_are_not_due(
    session_factory: sessionmaker[Session], service_id: int
) -> None:
    monitoring = MonitoringService(session_factory)

    opened = []
    for minute in range(3):
        now = NOW + timedelta(minutes=minute)
        stats = await run_cycle(monitoring, DownChecker(now), now=now)
        assert stats.checked == 1
        opened.append(stats.incidents_opened)

    assert opened == [0, 0, 1]

    too_early = NOW + timedelta(minutes=2, seconds=30)
    stats = await run_cycle(monitoring, DownChecker(too_early), now=too_early)
    assert stats.checked == 0


class GhostChecker:
    """Returns a result for a service that no longer exists."""

    async def check(self, service: Service) -> CheckResult:
        return CheckResult(service_id=999_999, checked_at=NOW, status=DOWN, error="timeout")


async def test_cycle_skips_results_of_deleted_services(
    session_factory: sessionmaker[Session], service_id: int
) -> None:
    stats = await run_cycle(MonitoringService(session_factory), GhostChecker(), now=NOW)
    assert stats.skipped == 1
    assert stats.checked == 0
