from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from uptime_monitor.domain.errors import EmailAlreadyRegisteredError, IncidentAlreadyOpenError
from uptime_monitor.domain.models import CheckResult, CheckStatus, Role, Service
from uptime_monitor.storage.models import UserModel
from uptime_monitor.storage.repositories import (
    CheckRepository,
    IncidentRepository,
    ServiceRepository,
    UserRepository,
)

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


@pytest.fixture
def service_id(session: Session) -> int:
    owner = UserModel(email="owner@example.com", password_hash="x", role=Role.OWNER)
    session.add(owner)
    session.flush()
    saved = ServiceRepository(session).add(
        Service(name="API", url="https://example.com/health"), owner_id=owner.id
    )
    assert saved.id is not None
    return saved.id


def make_check(service_id: int, minutes_ago: int, status: CheckStatus) -> CheckResult:
    return CheckResult(
        service_id=service_id,
        checked_at=NOW - timedelta(minutes=minutes_ago),
        status=status,
        http_status=200 if status is CheckStatus.UP else None,
    )


def test_service_roundtrip(session: Session, service_id: int) -> None:
    repo = ServiceRepository(session)
    loaded = repo.get(service_id)
    assert loaded is not None
    assert loaded.name == "API"
    assert repo.get(999_999) is None
    assert [s.id for s in repo.iter_active()] == [service_id]


def test_recent_checks_are_newest_first_and_limited(session: Session, service_id: int) -> None:
    repo = CheckRepository(session)
    repo.add_many(make_check(service_id, m, CheckStatus.UP) for m in (30, 10, 20, 0))
    recent = repo.recent(service_id, limit=3)
    assert [c.checked_at for c in recent] == [
        NOW,
        NOW - timedelta(minutes=10),
        NOW - timedelta(minutes=20),
    ]


def test_last_checked_at(session: Session, service_id: int) -> None:
    repo = CheckRepository(session)
    repo.add_many(
        [make_check(service_id, 5, CheckStatus.DOWN), make_check(service_id, 1, CheckStatus.UP)]
    )
    assert repo.last_checked_at() == {service_id: NOW - timedelta(minutes=1)}


def test_incident_lifecycle_allows_reopen_after_close(session: Session, service_id: int) -> None:
    repo = IncidentRepository(session)
    opened = repo.open_incident(service_id, NOW)
    assert repo.get_open(service_id) is not None

    repo.close_incident(opened.close(NOW + timedelta(minutes=5)))
    assert repo.get_open(service_id) is None

    reopened = repo.open_incident(service_id, NOW + timedelta(minutes=10))
    assert reopened.id != opened.id


def test_second_open_incident_is_rejected_by_database(session: Session, service_id: int) -> None:
    repo = IncidentRepository(session)
    repo.open_incident(service_id, NOW)
    with pytest.raises(IncidentAlreadyOpenError):
        repo.open_incident(service_id, NOW + timedelta(minutes=1))
    assert repo.get_open(service_id) is not None


def test_add_if_absent_ignores_duplicates(session: Session, service_id: int) -> None:
    repo = CheckRepository(session)
    check = make_check(service_id, 1, CheckStatus.UP)
    assert repo.add_if_absent(check) is True
    assert repo.add_if_absent(check) is False
    assert len(repo.recent(service_id, limit=10)) == 1


def test_user_repository_add_and_lookup(session: Session) -> None:
    repo = UserRepository(session)
    created = repo.add("a@example.com", "hash", Role.VIEWER)

    assert repo.get(created.id) == created
    found = repo.get_with_hash("a@example.com")
    assert found is not None
    assert found[1] == "hash"
    assert repo.get_with_hash("missing@example.com") is None


def test_duplicate_email_is_rejected(session: Session) -> None:
    repo = UserRepository(session)
    repo.add("a@example.com", "hash", Role.VIEWER)
    with pytest.raises(EmailAlreadyRegisteredError):
        repo.add("a@example.com", "hash", Role.VIEWER)
