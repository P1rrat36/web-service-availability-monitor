from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session, sessionmaker

from uptime_monitor.domain.models import CheckStatus
from uptime_monitor.pagination import require_aware
from uptime_monitor.storage.database import transaction
from uptime_monitor.storage.models import CheckModel, IncidentModel, ServiceModel


@dataclass(frozen=True, slots=True)
class ServiceReport:
    service_id: int
    name: str
    total_checks: int
    failed_checks: int
    uptime_percent: float | None
    avg_latency_ms: float | None
    p95_latency_ms: float | None
    incidents_in_period: int
    open_incidents: int


def _round(value: object) -> float | None:
    return None if value is None else round(float(str(value)), 1)


class ReportService:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def build(self, *, since: datetime, until: datetime, limit: int) -> list[ServiceReport]:
        """Active services, worst uptime first. Latency covers checks that got a response."""
        require_aware(since, "since")
        require_aware(until, "until")

        names_stmt = select(ServiceModel.id, ServiceModel.name).where(
            ServiceModel.is_active.is_(True)
        )
        checks_stmt = (
            select(
                CheckModel.service_id,
                func.count(),
                func.count().filter(CheckModel.status == CheckStatus.DOWN),
                func.avg(CheckModel.latency_ms),
                func.percentile_cont(0.95).within_group(CheckModel.latency_ms),
            )
            .where(CheckModel.checked_at >= since, CheckModel.checked_at < until)
            .group_by(CheckModel.service_id)
        )
        incidents_stmt = select(
            IncidentModel.service_id,
            func.count().filter(
                and_(IncidentModel.opened_at >= since, IncidentModel.opened_at < until)
            ),
            func.count().filter(IncidentModel.closed_at.is_(None)),
        ).group_by(IncidentModel.service_id)

        with transaction(self._session_factory) as session:
            names = dict(session.execute(names_stmt).tuples().all())
            check_rows = {
                sid: (int(total), int(failed), avg, p95)
                for sid, total, failed, avg, p95 in session.execute(checks_stmt)
            }
            incident_rows = {
                sid: (int(in_period), int(open_now))
                for sid, in_period, open_now in session.execute(incidents_stmt)
            }

        reports: list[ServiceReport] = []
        for service_id, name in names.items():
            total, failed, avg, p95 = check_rows.get(service_id, (0, 0, None, None))
            in_period, open_now = incident_rows.get(service_id, (0, 0))
            uptime = round(100.0 * (total - failed) / total, 2) if total else None
            reports.append(
                ServiceReport(
                    service_id=service_id,
                    name=name,
                    total_checks=total,
                    failed_checks=failed,
                    uptime_percent=uptime,
                    avg_latency_ms=_round(avg),
                    p95_latency_ms=_round(p95),
                    incidents_in_period=in_period,
                    open_incidents=open_now,
                )
            )
        reports.sort(key=lambda r: (r.uptime_percent is None, r.uptime_percent or 0.0, r.name))
        return reports[:limit]
