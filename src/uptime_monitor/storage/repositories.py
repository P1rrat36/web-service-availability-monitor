from collections.abc import Iterable, Iterator
from datetime import datetime

from sqlalchemy import func, insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from uptime_monitor.domain.errors import (
    EmailAlreadyRegisteredError,
    IncidentAlreadyOpenError,
    InvalidValueError,
    NotFoundError,
)
from uptime_monitor.domain.models import CheckResult, Incident, Role, Service, User
from uptime_monitor.storage.models import CheckModel, IncidentModel, ServiceModel, UserModel


def _to_user(row: UserModel) -> User:
    return User(id=row.id, email=row.email, role=row.role)


def _to_service(row: ServiceModel) -> Service:
    return Service(
        id=row.id,
        name=row.name,
        url=row.url,
        interval_seconds=row.interval_seconds,
        timeout_seconds=row.timeout_seconds,
        expected_status=row.expected_status,
        failure_threshold=row.failure_threshold,
    )


def _to_check(row: CheckModel) -> CheckResult:
    return CheckResult(
        service_id=row.service_id,
        checked_at=row.checked_at,
        status=row.status,
        http_status=row.http_status,
        latency_ms=row.latency_ms,
        error=row.error,
    )


def _to_incident(row: IncidentModel) -> Incident:
    return Incident(
        id=row.id,
        service_id=row.service_id,
        opened_at=row.opened_at,
        closed_at=row.closed_at,
    )


class UserRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, email: str, password_hash: str, role: Role) -> User:
        row = UserModel(email=email, password_hash=password_hash, role=role)
        try:
            with self._session.begin_nested():
                self._session.add(row)
        except IntegrityError as exc:
            raise EmailAlreadyRegisteredError("email is already registered") from exc
        return _to_user(row)

    def get(self, user_id: int) -> User | None:
        row = self._session.get(UserModel, user_id)
        return None if row is None else _to_user(row)

    def get_with_hash(self, email: str) -> tuple[User, str] | None:
        row = self._session.scalars(select(UserModel).where(UserModel.email == email)).first()
        return None if row is None else (_to_user(row), row.password_hash)


class ServiceRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, service: Service, owner_id: int) -> Service:
        row = ServiceModel(
            owner_id=owner_id,
            name=service.name,
            url=service.url,
            interval_seconds=service.interval_seconds,
            timeout_seconds=service.timeout_seconds,
            expected_status=service.expected_status,
            failure_threshold=service.failure_threshold,
        )
        self._session.add(row)
        self._session.flush()
        return _to_service(row)

    def get(self, service_id: int) -> Service | None:
        row = self._session.get(ServiceModel, service_id)
        return None if row is None else _to_service(row)

    def get_for_update(self, service_id: int) -> Service | None:
        """Load a service and lock its row until the end of the transaction."""
        stmt = select(ServiceModel).where(ServiceModel.id == service_id).with_for_update()
        row = self._session.scalars(stmt).first()
        return None if row is None else _to_service(row)

    def iter_active(self, batch_size: int = 500) -> Iterator[Service]:
        stmt = (
            select(ServiceModel)
            .where(ServiceModel.is_active.is_(True))
            .order_by(ServiceModel.id)
            .execution_options(yield_per=batch_size)
        )
        for row in self._session.scalars(stmt):
            yield _to_service(row)


class CheckRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_many(self, results: Iterable[CheckResult]) -> int:
        rows = [
            {
                "service_id": r.service_id,
                "checked_at": r.checked_at,
                "status": r.status,
                "http_status": r.http_status,
                "latency_ms": r.latency_ms,
                "error": r.error,
            }
            for r in results
        ]
        if rows:
            self._session.execute(insert(CheckModel), rows)
        return len(rows)

    def add_if_absent(self, result: CheckResult) -> bool:
        """Insert a check; return False if the same (service, timestamp) already exists."""
        stmt = (
            pg_insert(CheckModel)
            .values(
                service_id=result.service_id,
                checked_at=result.checked_at,
                status=result.status,
                http_status=result.http_status,
                latency_ms=result.latency_ms,
                error=result.error,
            )
            .on_conflict_do_nothing(index_elements=["service_id", "checked_at"])
            .returning(CheckModel.id)
        )
        return self._session.execute(stmt).scalar_one_or_none() is not None

    def recent(self, service_id: int, limit: int) -> list[CheckResult]:
        """Newest first."""
        stmt = (
            select(CheckModel)
            .where(CheckModel.service_id == service_id)
            .order_by(CheckModel.checked_at.desc())
            .limit(limit)
        )
        return [_to_check(row) for row in self._session.scalars(stmt)]

    def last_checked_at(self) -> dict[int, datetime]:
        stmt = select(CheckModel.service_id, func.max(CheckModel.checked_at)).group_by(
            CheckModel.service_id
        )
        return {sid: ts for sid, ts in self._session.execute(stmt) if ts is not None}


class IncidentRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_open(self, service_id: int) -> Incident | None:
        stmt = select(IncidentModel).where(
            IncidentModel.service_id == service_id, IncidentModel.closed_at.is_(None)
        )
        row = self._session.scalars(stmt).first()
        return None if row is None else _to_incident(row)

    def open_incident(self, service_id: int, at: datetime) -> Incident:
        row = IncidentModel(service_id=service_id, opened_at=at)
        try:
            with self._session.begin_nested():
                self._session.add(row)
        except IntegrityError as exc:
            if self.get_open(service_id) is not None:
                raise IncidentAlreadyOpenError(
                    f"service {service_id} has an open incident"
                ) from exc
            raise
        return _to_incident(row)

    def close_incident(self, incident: Incident) -> None:
        if incident.id is None or incident.closed_at is None:
            raise InvalidValueError("incident must be persisted and closed")
        row = self._session.get(IncidentModel, incident.id)
        if row is None:
            raise NotFoundError(f"incident {incident.id} not found")
        row.closed_at = incident.closed_at
        self._session.flush()
