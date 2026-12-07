from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Query

from uptime_monitor.api.deps import CtxDep, CurrentUser
from uptime_monitor.api.schemas import AvailabilityResponse

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/availability")
def availability(
    ctx: CtxDep,
    _user: CurrentUser,
    hours: Annotated[float, Query(gt=0, le=720)] = 24.0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[AvailabilityResponse]:
    """Availability summary per active service, worst uptime first."""
    until = datetime.now(UTC)
    reports = ctx.reports.build(since=until - timedelta(hours=hours), until=until, limit=limit)
    return [AvailabilityResponse.from_domain(r) for r in reports]
