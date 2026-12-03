from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Query

from uptime_monitor.api.deps import CtxDep, CurrentUser
from uptime_monitor.api.schemas import (
    CheckPage,
    CheckResponse,
    IncidentPage,
    IncidentResponse,
)
from uptime_monitor.domain.models import CheckStatus, IncidentStatus
from uptime_monitor.pagination import MAX_LIMIT

router = APIRouter(tags=["history"])

Limit = Annotated[int, Query(ge=1, le=MAX_LIMIT)]


@router.get("/services/{service_id}/checks")
def list_checks(
    service_id: int,
    ctx: CtxDep,
    _user: CurrentUser,
    status: CheckStatus | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: Limit = 50,
    cursor: str | None = None,
) -> CheckPage:
    page = ctx.history.list_checks(
        service_id, status=status, since=since, until=until, cursor=cursor, limit=limit
    )
    return CheckPage(
        items=[CheckResponse.from_domain(c) for c in page.items],
        next_cursor=page.next_cursor,
    )


@router.get("/incidents")
def list_incidents(
    ctx: CtxDep,
    _user: CurrentUser,
    service_id: int | None = None,
    status: IncidentStatus | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: Limit = 50,
    cursor: str | None = None,
) -> IncidentPage:
    page = ctx.history.list_incidents(
        service_id=service_id,
        status=status,
        since=since,
        until=until,
        cursor=cursor,
        limit=limit,
    )
    return IncidentPage(
        items=[IncidentResponse.from_domain(i) for i in page.items],
        next_cursor=page.next_cursor,
    )


@router.get("/incidents/{incident_id}")
def get_incident(incident_id: int, ctx: CtxDep, _user: CurrentUser) -> IncidentResponse:
    return IncidentResponse.from_domain(ctx.history.get_incident(incident_id))
