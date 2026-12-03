from datetime import datetime

from sqlalchemy.orm import Session, sessionmaker

from uptime_monitor.domain.errors import InvalidValueError, NotFoundError
from uptime_monitor.domain.models import CheckResult, CheckStatus, Incident, IncidentStatus
from uptime_monitor.pagination import (
    Page,
    build_page,
    decode_time_cursor,
    decode_time_id_cursor,
    encode_cursor,
    require_aware,
    validate_limit,
)
from uptime_monitor.storage.database import transaction
from uptime_monitor.storage.repositories import (
    CheckRepository,
    IncidentRepository,
    ServiceRepository,
)


def _incident_id(incident: Incident) -> int:
    if incident.id is None:
        raise InvalidValueError("incident must be persisted")
    return incident.id


class HistoryService:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def list_checks(
        self,
        service_id: int,
        *,
        status: CheckStatus | None,
        since: datetime | None,
        until: datetime | None,
        cursor: str | None,
        limit: int,
    ) -> Page[CheckResult]:
        validate_limit(limit)
        require_aware(since, "since")
        require_aware(until, "until")
        before = decode_time_cursor(cursor) if cursor else None
        with transaction(self._session_factory) as session:
            if ServiceRepository(session).get(service_id) is None:
                raise NotFoundError("service not found")
            rows = CheckRepository(session).list_page(
                service_id=service_id,
                status=status,
                since=since,
                until=until,
                before=before,
                limit=limit + 1,
            )
        return build_page(rows, limit, lambda c: encode_cursor(c.checked_at))

    def list_incidents(
        self,
        *,
        service_id: int | None,
        status: IncidentStatus | None,
        since: datetime | None,
        until: datetime | None,
        cursor: str | None,
        limit: int,
    ) -> Page[Incident]:
        validate_limit(limit)
        require_aware(since, "since")
        require_aware(until, "until")
        before = decode_time_id_cursor(cursor) if cursor else None
        with transaction(self._session_factory) as session:
            rows = IncidentRepository(session).list_page(
                service_id=service_id,
                status=status,
                since=since,
                until=until,
                before=before,
                limit=limit + 1,
            )
        return build_page(rows, limit, lambda i: encode_cursor(i.opened_at, _incident_id(i)))

    def get_incident(self, incident_id: int) -> Incident:
        with transaction(self._session_factory) as session:
            incident = IncidentRepository(session).get(incident_id)
        if incident is None:
            raise NotFoundError("incident not found")
        return incident
