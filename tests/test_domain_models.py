from datetime import UTC, datetime, timedelta

import pytest

from uptime_monitor.domain.errors import IncidentStateError, InvalidValueError
from uptime_monitor.domain.models import (
    CheckResult,
    CheckStatus,
    Incident,
    IncidentStatus,
    Service,
)

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def test_service_defaults_are_valid() -> None:
    service = Service(name="API", url="https://example.com/health")
    assert service.failure_threshold == 3


@pytest.mark.parametrize(
    "kwargs",
    [
        {"name": "  ", "url": "https://example.com"},
        {"name": "x", "url": "ftp://example.com"},
        {"name": "x", "url": "not a url"},
        {"name": "x", "url": "https://example.com", "interval_seconds": 1},
        {"name": "x", "url": "https://example.com", "timeout_seconds": 0},
        {"name": "x", "url": "https://example.com", "timeout_seconds": 120},
        {"name": "x", "url": "https://example.com", "expected_status": 700},
        {"name": "x", "url": "https://example.com", "failure_threshold": 0},
    ],
)
def test_service_rejects_invalid_data(kwargs: dict[str, object]) -> None:
    with pytest.raises(InvalidValueError):
        Service(**kwargs)  # type: ignore[arg-type]


def test_check_requires_timezone() -> None:
    with pytest.raises(InvalidValueError):
        CheckResult(service_id=1, checked_at=datetime(2026, 1, 1), status=CheckStatus.DOWN)


def test_up_check_requires_http_status() -> None:
    with pytest.raises(InvalidValueError):
        CheckResult(service_id=1, checked_at=NOW, status=CheckStatus.UP)


def test_incident_close_returns_new_closed_incident() -> None:
    incident = Incident(service_id=1, opened_at=NOW)
    closed = incident.close(NOW + timedelta(minutes=5))
    assert incident.status is IncidentStatus.OPEN
    assert closed.status is IncidentStatus.CLOSED
    assert closed.duration == timedelta(minutes=5)


def test_incident_cannot_be_closed_twice() -> None:
    closed = Incident(service_id=1, opened_at=NOW).close(NOW + timedelta(minutes=1))
    with pytest.raises(IncidentStateError):
        closed.close(NOW + timedelta(minutes=2))


def test_incident_cannot_close_before_open() -> None:
    with pytest.raises(InvalidValueError):
        Incident(service_id=1, opened_at=NOW).close(NOW - timedelta(seconds=1))
