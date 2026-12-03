from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum
from urllib.parse import urlparse

from uptime_monitor.domain.errors import IncidentStateError, InvalidValueError


class Role(StrEnum):
    OWNER = "owner"
    VIEWER = "viewer"


@dataclass(frozen=True, slots=True)
class User:
    id: int
    email: str
    role: Role

    def __post_init__(self) -> None:
        if "@" not in self.email:
            raise InvalidValueError("invalid email")


class CheckStatus(StrEnum):
    UP = "up"
    DOWN = "down"


class IncidentStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


def _require_aware(value: datetime, field: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise InvalidValueError(f"{field} must be timezone-aware")


@dataclass(frozen=True, slots=True)
class Service:
    name: str
    url: str
    interval_seconds: int = 60
    timeout_seconds: float = 5.0
    expected_status: int = 200
    failure_threshold: int = 3
    id: int | None = None
    is_active: bool = True
    owner_id: int | None = None

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise InvalidValueError("name must not be empty")
        parsed = urlparse(self.url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise InvalidValueError(f"invalid url: {self.url!r}")
        if self.interval_seconds < 5:
            raise InvalidValueError("interval_seconds must be >= 5")
        if not 0 < self.timeout_seconds <= self.interval_seconds:
            raise InvalidValueError("timeout_seconds must be in (0, interval_seconds]")
        if not 100 <= self.expected_status <= 599:
            raise InvalidValueError("expected_status must be a valid HTTP status")
        if self.failure_threshold < 1:
            raise InvalidValueError("failure_threshold must be >= 1")


@dataclass(frozen=True, slots=True)
class CheckResult:
    service_id: int
    checked_at: datetime
    status: CheckStatus
    http_status: int | None = None
    latency_ms: float | None = None
    error: str | None = None

    def __post_init__(self) -> None:
        _require_aware(self.checked_at, "checked_at")
        if self.latency_ms is not None and self.latency_ms < 0:
            raise InvalidValueError("latency_ms must be >= 0")
        if self.status is CheckStatus.UP and self.http_status is None:
            raise InvalidValueError("an UP check must have http_status")


@dataclass(frozen=True, slots=True)
class Incident:
    service_id: int
    opened_at: datetime
    closed_at: datetime | None = None
    id: int | None = None

    def __post_init__(self) -> None:
        _require_aware(self.opened_at, "opened_at")
        if self.closed_at is not None:
            _require_aware(self.closed_at, "closed_at")
            if self.closed_at < self.opened_at:
                raise InvalidValueError("closed_at must not be before opened_at")

    @property
    def status(self) -> IncidentStatus:
        return IncidentStatus.OPEN if self.closed_at is None else IncidentStatus.CLOSED

    @property
    def duration(self) -> timedelta | None:
        return None if self.closed_at is None else self.closed_at - self.opened_at

    def close(self, at: datetime) -> "Incident":
        if self.status is IncidentStatus.CLOSED:
            raise IncidentStateError("incident is already closed")
        return replace(self, closed_at=at)


@dataclass(frozen=True, slots=True)
class Subscription:
    user_id: int
    service_id: int
    notify_on_incident: bool = True
