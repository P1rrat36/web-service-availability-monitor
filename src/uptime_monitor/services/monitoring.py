from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session, sessionmaker

from uptime_monitor.domain.errors import NotFoundError
from uptime_monitor.domain.models import CheckResult, Service
from uptime_monitor.domain.rules import IncidentAction, decide_incident_action
from uptime_monitor.sources.scheduler import iter_due_services
from uptime_monitor.storage.database import transaction
from uptime_monitor.storage.repositories import (
    CheckRepository,
    IncidentRepository,
    ServiceRepository,
)


@dataclass(frozen=True, slots=True)
class CheckOutcome:
    check: CheckResult
    action: IncidentAction
    duplicate: bool = False


class MonitoringService:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def list_due_services(self, now: datetime) -> list[Service]:
        with transaction(self._session_factory) as session:
            services = ServiceRepository(session).iter_active()
            last_checked = CheckRepository(session).last_checked_at()
            return list(iter_due_services(services, last_checked, now))

    def record_check(self, result: CheckResult) -> CheckOutcome:
        """Persist a check and open or close the incident, atomically and idempotently."""
        with transaction(self._session_factory) as session:
            services = ServiceRepository(session)
            checks = CheckRepository(session)
            incidents = IncidentRepository(session)

            service = services.get_for_update(result.service_id)
            if service is None:
                raise NotFoundError(f"service {result.service_id} not found")

            if not checks.add_if_absent(result):
                return CheckOutcome(result, IncidentAction.NONE, duplicate=True)

            open_incident = incidents.get_open(result.service_id)
            recent = checks.recent(result.service_id, service.failure_threshold)
            action = decide_incident_action(open_incident, recent, service.failure_threshold)

            if action is IncidentAction.OPEN:
                incidents.open_incident(result.service_id, result.checked_at)
            elif action is IncidentAction.CLOSE and open_incident is not None:
                closed_at = max(result.checked_at, open_incident.opened_at)
                incidents.close_incident(open_incident.close(closed_at))

            return CheckOutcome(result, action)
