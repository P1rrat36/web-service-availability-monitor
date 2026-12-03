from collections.abc import Iterable, Iterator
from datetime import datetime

from sqlalchemy import delete, func, insert, select, tuple_
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from uptime_monitor.domain.errors import (
    EmailAlreadyRegisteredError,
    IncidentAlreadyOpenError,
    InvalidValueError,
    NotFoundError,
    ServiceAlreadyExistsError,
)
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
from uptime_monitor.storage.models import (
    CheckModel,
    IncidentModel,
    ServiceModel,
    SubscriptionModel,
    UserModel,
)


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
        is_active=row.is_active,
        owner_id=row.owner_id,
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

    def list_page(self, *, after_id: int | None, limit: int) -> list[User]:
        stmt = select(UserModel).order_by(UserModel.id).limit(limit)
        if after_id is not None:
            stmt = stmt.where(UserModel.id > after_id)
        return [_to_user(row) for row in self._session.scalars(stmt)]

    def set_role(self, user_id: int, role: Role) -> User:
        row = self._session.get(UserModel, user_id)
        if row is None:
            raise NotFoundError("user not found")
        row.role = role
        self._session.flush()
        return _to_user(row)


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
            is_active=service.is_active,
        )
        try:
            with self._session.begin_nested():
                self._session.add(row)
        except IntegrityError as exc:
            raise ServiceAlreadyExistsError("a service with this url already exists") from exc
        return _to_service(row)

    def get(self, service_id: int) -> Service | None:
        row = self._session.get(ServiceModel, service_id)
        return None if row is None else _to_service(row)

    def get_for_update(self, service_id: int) -> Service | None:
        """Load a service and lock its row until the end of the transaction."""
        stmt = select(ServiceModel).where(ServiceModel.id == service_id).with_for_update()
        row = self._session.scalars(stmt).first()
        return None if row is None else _to_service(row)

    def save(self, service: Service) -> Service:
        if service.id is None:
            raise InvalidValueError("service must be persisted")
        row = self._session.get(ServiceModel, service.id)
        if row is None:
            raise NotFoundError("service not found")
        try:
            with self._session.begin_nested():
                row.name = service.name
                row.url = service.url
                row.interval_seconds = service.interval_seconds
                row.timeout_seconds = service.timeout_seconds
                row.expected_status = service.expected_status
                row.failure_threshold = service.failure_threshold
                row.is_active = service.is_active
        except IntegrityError as exc:
            raise ServiceAlreadyExistsError("a service with this url already exists") from exc
        return _to_service(row)

    def delete(self, service_id: int) -> bool:
        """Checks, incidents and subscriptions are removed by ON DELETE CASCADE."""
        stmt = delete(ServiceModel).where(ServiceModel.id == service_id).returning(ServiceModel.id)
        return self._session.execute(stmt).first() is not None

    def iter_active(self, batch_size: int = 500) -> Iterator[Service]:
        stmt = (
            select(ServiceModel)
            .where(ServiceModel.is_active.is_(True))
            .order_by(ServiceModel.id)
            .execution_options(yield_per=batch_size)
        )
        for row in self._session.scalars(stmt):
            yield _to_service(row)

    def list_page(
        self,
        *,
        name_contains: str | None,
        is_active: bool | None,
        after_id: int | None,
        limit: int,
    ) -> list[Service]:
        stmt = select(ServiceModel).order_by(ServiceModel.id).limit(limit)
        if name_contains:
            stmt = stmt.where(ServiceModel.name.icontains(name_contains, autoescape=True))
        if is_active is not None:
            stmt = stmt.where(ServiceModel.is_active.is_(is_active))
        if after_id is not None:
            stmt = stmt.where(ServiceModel.id > after_id)
        return [_to_service(row) for row in self._session.scalars(stmt)]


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
        """Latest check per active service, one index probe per service."""
        latest = (
            select(func.max(CheckModel.checked_at))
            .where(CheckModel.service_id == ServiceModel.id)
            .scalar_subquery()
        )
        stmt = select(ServiceModel.id, latest).where(ServiceModel.is_active.is_(True))
        return {sid: ts for sid, ts in self._session.execute(stmt) if ts is not None}

    def list_page(
        self,
        *,
        service_id: int,
        status: CheckStatus | None,
        since: datetime | None,
        until: datetime | None,
        before: datetime | None,
        limit: int,
    ) -> list[CheckResult]:
        stmt = (
            select(CheckModel)
            .where(CheckModel.service_id == service_id)
            .order_by(CheckModel.checked_at.desc())
            .limit(limit)
        )
        if status is not None:
            stmt = stmt.where(CheckModel.status == status)
        if since is not None:
            stmt = stmt.where(CheckModel.checked_at >= since)
        if until is not None:
            stmt = stmt.where(CheckModel.checked_at < until)
        if before is not None:
            stmt = stmt.where(CheckModel.checked_at < before)
        return [_to_check(row) for row in self._session.scalars(stmt)]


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

    def get(self, incident_id: int) -> Incident | None:
        row = self._session.get(IncidentModel, incident_id)
        return None if row is None else _to_incident(row)

    def list_page(
        self,
        *,
        service_id: int | None,
        status: IncidentStatus | None,
        since: datetime | None,
        until: datetime | None,
        before: tuple[datetime, int] | None,
        limit: int,
    ) -> list[Incident]:
        stmt = (
            select(IncidentModel)
            .order_by(IncidentModel.opened_at.desc(), IncidentModel.id.desc())
            .limit(limit)
        )
        if service_id is not None:
            stmt = stmt.where(IncidentModel.service_id == service_id)
        if status is IncidentStatus.OPEN:
            stmt = stmt.where(IncidentModel.closed_at.is_(None))
        elif status is IncidentStatus.CLOSED:
            stmt = stmt.where(IncidentModel.closed_at.is_not(None))
        if since is not None:
            stmt = stmt.where(IncidentModel.opened_at >= since)
        if until is not None:
            stmt = stmt.where(IncidentModel.opened_at < until)
        if before is not None:
            stmt = stmt.where(tuple_(IncidentModel.opened_at, IncidentModel.id) < tuple_(*before))
        return [_to_incident(row) for row in self._session.scalars(stmt)]


class SubscriptionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert(self, user_id: int, service_id: int, notify_on_incident: bool) -> Subscription:
        stmt = (
            pg_insert(SubscriptionModel)
            .values(user_id=user_id, service_id=service_id, notify_on_incident=notify_on_incident)
            .on_conflict_do_update(
                index_elements=["user_id", "service_id"],
                set_={"notify_on_incident": notify_on_incident},
            )
        )
        self._session.execute(stmt)
        return Subscription(user_id, service_id, notify_on_incident)

    def remove(self, user_id: int, service_id: int) -> bool:
        stmt = (
            delete(SubscriptionModel)
            .where(
                SubscriptionModel.user_id == user_id,
                SubscriptionModel.service_id == service_id,
            )
            .returning(SubscriptionModel.user_id)
        )
        return self._session.execute(stmt).first() is not None

    def list_for_user(self, user_id: int) -> list[Subscription]:
        stmt = (
            select(SubscriptionModel)
            .where(SubscriptionModel.user_id == user_id)
            .order_by(SubscriptionModel.service_id)
        )
        return [
            Subscription(r.user_id, r.service_id, r.notify_on_incident)
            for r in self._session.scalars(stmt)
        ]
