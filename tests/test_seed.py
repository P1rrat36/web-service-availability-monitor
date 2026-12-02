from sqlalchemy import func, select
from sqlalchemy.orm import Session

from uptime_monitor.storage.models import IncidentModel
from uptime_monitor.storage.seed import seed


def test_seed_creates_consistent_data(session: Session) -> None:
    stats = seed(session, service_count=5, checks_per_service=60)

    assert stats.services == 5
    assert stats.checks == 300
    assert stats.subscriptions == 15

    open_count = session.scalar(
        select(func.count()).select_from(IncidentModel).where(IncidentModel.closed_at.is_(None))
    )
    assert open_count == 1
