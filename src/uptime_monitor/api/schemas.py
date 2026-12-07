from dataclasses import asdict
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, SecretStr

from uptime_monitor.domain.errors import InvalidValueError
from uptime_monitor.domain.models import (
    CheckResult,
    CheckStatus,
    Incident,
    IncidentStatus,
    Role,
    Service,
    Subscription,
    User,
)
from uptime_monitor.services.reports import ServiceReport

EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class RegisterRequest(BaseModel):
    email: str = Field(pattern=EMAIL_PATTERN, max_length=255)
    password: SecretStr = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(max_length=255)
    password: SecretStr = Field(max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int


class UserResponse(BaseModel):
    id: int
    email: str
    role: Role

    @classmethod
    def from_domain(cls, user: User) -> "UserResponse":
        return cls(id=user.id, email=user.email, role=user.role)


class UserPage(BaseModel):
    items: list[UserResponse]
    next_cursor: str | None


class RoleUpdate(BaseModel):
    role: Role


class ServiceCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(max_length=2048)
    interval_seconds: int = Field(default=60, ge=5, le=86_400)
    timeout_seconds: float = Field(default=5.0, gt=0, le=120)
    expected_status: int = Field(default=200, ge=100, le=599)
    failure_threshold: int = Field(default=3, ge=1, le=20)


class ServiceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    url: str | None = Field(default=None, max_length=2048)
    interval_seconds: int | None = Field(default=None, ge=5, le=86_400)
    timeout_seconds: float | None = Field(default=None, gt=0, le=120)
    expected_status: int | None = Field(default=None, ge=100, le=599)
    failure_threshold: int | None = Field(default=None, ge=1, le=20)
    is_active: bool | None = None


class ServiceResponse(BaseModel):
    id: int
    name: str
    url: str
    interval_seconds: int
    timeout_seconds: float
    expected_status: int
    failure_threshold: int
    is_active: bool
    owner_id: int

    @classmethod
    def from_domain(cls, service: Service) -> "ServiceResponse":
        if service.id is None or service.owner_id is None:
            raise InvalidValueError("service must be persisted")
        return cls(
            id=service.id,
            name=service.name,
            url=service.url,
            interval_seconds=service.interval_seconds,
            timeout_seconds=service.timeout_seconds,
            expected_status=service.expected_status,
            failure_threshold=service.failure_threshold,
            is_active=service.is_active,
            owner_id=service.owner_id,
        )


class ServicePage(BaseModel):
    items: list[ServiceResponse]
    next_cursor: str | None


class SubscriptionUpdate(BaseModel):
    notify_on_incident: bool = True


class SubscriptionResponse(BaseModel):
    service_id: int
    notify_on_incident: bool

    @classmethod
    def from_domain(cls, sub: Subscription) -> "SubscriptionResponse":
        return cls(service_id=sub.service_id, notify_on_incident=sub.notify_on_incident)


class CheckResponse(BaseModel):
    checked_at: datetime
    status: CheckStatus
    http_status: int | None
    latency_ms: float | None
    error: str | None

    @classmethod
    def from_domain(cls, check: CheckResult) -> "CheckResponse":
        return cls(
            checked_at=check.checked_at,
            status=check.status,
            http_status=check.http_status,
            latency_ms=check.latency_ms,
            error=check.error,
        )


class CheckPage(BaseModel):
    items: list[CheckResponse]
    next_cursor: str | None


class IncidentResponse(BaseModel):
    id: int
    service_id: int
    status: IncidentStatus
    opened_at: datetime
    closed_at: datetime | None
    duration_seconds: float | None

    @classmethod
    def from_domain(cls, incident: Incident) -> "IncidentResponse":
        if incident.id is None:
            raise InvalidValueError("incident must be persisted")
        duration = incident.duration
        return cls(
            id=incident.id,
            service_id=incident.service_id,
            status=incident.status,
            opened_at=incident.opened_at,
            closed_at=incident.closed_at,
            duration_seconds=None if duration is None else duration.total_seconds(),
        )


class IncidentPage(BaseModel):
    items: list[IncidentResponse]
    next_cursor: str | None


class AvailabilityResponse(BaseModel):
    service_id: int
    name: str
    total_checks: int
    failed_checks: int
    uptime_percent: float | None
    avg_latency_ms: float | None
    p95_latency_ms: float | None
    incidents_in_period: int
    open_incidents: int

    @classmethod
    def from_domain(cls, report: ServiceReport) -> "AvailabilityResponse":
        return cls(**asdict(report))
