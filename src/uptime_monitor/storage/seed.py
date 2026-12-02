import random
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from uptime_monitor.config import get_settings
from uptime_monitor.domain.models import CheckResult, CheckStatus, Incident, Role
from uptime_monitor.domain.rules import IncidentAction, decide_incident_action
from uptime_monitor.security import hash_password
from uptime_monitor.storage.database import (
    create_db_engine,
    create_session_factory,
    transaction,
)
from uptime_monitor.storage.models import (
    IncidentModel,
    ServiceModel,
    SubscriptionModel,
    UserModel,
)
from uptime_monitor.storage.repositories import CheckRepository

DEMO_PASSWORD = "demo-password"  # noqa: S105  (development data only)


@dataclass(frozen=True, slots=True)
class SeedStats:
    users: int
    services: int
    checks: int
    incidents: int
    subscriptions: int


def _statuses(rng: random.Random, count: int, *, ongoing_outage: bool) -> list[CheckStatus]:
    statuses = [CheckStatus.UP] * count
    if count > 30 and rng.random() < 0.4:
        start = rng.randrange(10, count - 20)
        for k in range(start, start + rng.randint(3, 8)):
            statuses[k] = CheckStatus.DOWN
    if ongoing_outage:
        statuses[-5:] = [CheckStatus.DOWN] * 5
    return statuses


def _make_result(
    rng: random.Random, service_id: int, checked_at: datetime, status: CheckStatus
) -> CheckResult:
    if status is CheckStatus.UP:
        return CheckResult(
            service_id=service_id,
            checked_at=checked_at,
            status=status,
            http_status=200,
            latency_ms=round(rng.uniform(40, 400), 1),
        )
    if rng.random() < 0.5:
        return CheckResult(
            service_id=service_id,
            checked_at=checked_at,
            status=status,
            http_status=503,
            latency_ms=round(rng.uniform(40, 400), 1),
            error="unexpected status 503",
        )
    return CheckResult(service_id=service_id, checked_at=checked_at, status=status, error="timeout")


def seed(
    session: Session,
    *,
    service_count: int = 40,
    checks_per_service: int = 250,
    rng_seed: int = 42,
) -> SeedStats:
    if session.scalar(select(func.count()).select_from(ServiceModel)):
        raise ValueError("database is not empty, refusing to seed")

    rng = random.Random(rng_seed)  # noqa: S311
    password_hash = hash_password(DEMO_PASSWORD)
    now = datetime.now(UTC).replace(second=0, microsecond=0)

    owner = UserModel(email="owner@example.com", password_hash=password_hash, role=Role.OWNER)
    viewers = [
        UserModel(email=f"viewer{i}@example.com", password_hash=password_hash, role=Role.VIEWER)
        for i in range(1, 4)
    ]
    session.add_all([owner, *viewers])
    session.flush()

    services = [
        ServiceModel(
            owner_id=owner.id,
            name=f"Service {i:03d}",
            url=f"https://svc-{i:03d}.example.com/health",
        )
        for i in range(service_count)
    ]
    session.add_all(services)
    session.flush()

    results: list[CheckResult] = []
    incidents: list[IncidentModel] = []
    for index, service in enumerate(services):
        threshold = service.failure_threshold
        statuses = _statuses(rng, checks_per_service, ongoing_outage=index == 0)
        window: deque[CheckResult] = deque(maxlen=threshold)
        open_incident: Incident | None = None

        for step, status in enumerate(statuses):
            checked_at = now - timedelta(seconds=60 * (checks_per_service - 1 - step))
            result = _make_result(rng, service.id, checked_at, status)
            results.append(result)
            window.appendleft(result)

            action = decide_incident_action(open_incident, list(window), threshold)
            if action is IncidentAction.OPEN:
                open_incident = Incident(service_id=service.id, opened_at=checked_at)
            elif action is IncidentAction.CLOSE and open_incident is not None:
                incidents.append(
                    IncidentModel(
                        service_id=service.id,
                        opened_at=open_incident.opened_at,
                        closed_at=checked_at,
                    )
                )
                open_incident = None

        if open_incident is not None:
            incidents.append(
                IncidentModel(service_id=service.id, opened_at=open_incident.opened_at)
            )

    CheckRepository(session).add_many(results)
    session.add_all(incidents)

    subscriptions = [
        SubscriptionModel(
            user_id=viewer.id, service_id=svc.id, notify_on_incident=rng.random() < 0.7
        )
        for viewer in viewers
        for svc in rng.sample(services, k=min(10, len(services)))
    ]
    session.add_all(subscriptions)
    session.flush()

    return SeedStats(
        users=1 + len(viewers),
        services=len(services),
        checks=len(results),
        incidents=len(incidents),
        subscriptions=len(subscriptions),
    )


def main() -> None:
    engine = create_db_engine(get_settings().database_url)
    with transaction(create_session_factory(engine)) as session:
        print(seed(session))


if __name__ == "__main__":
    main()
