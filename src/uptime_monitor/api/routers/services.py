from typing import Annotated

from fastapi import APIRouter, Query

from uptime_monitor.api.deps import CtxDep, CurrentUser, OwnerUser
from uptime_monitor.api.schemas import (
    ServiceCreate,
    ServicePage,
    ServiceResponse,
    ServiceUpdate,
    SubscriptionResponse,
    SubscriptionUpdate,
)
from uptime_monitor.domain.models import Service
from uptime_monitor.pagination import MAX_LIMIT

router = APIRouter(prefix="/services", tags=["services"])


@router.post("", status_code=201)
def create_service(body: ServiceCreate, ctx: CtxDep, actor: OwnerUser) -> ServiceResponse:
    service = Service(**body.model_dump())
    return ServiceResponse.from_domain(ctx.catalog.create(actor, service))


@router.get("")
def list_services(
    ctx: CtxDep,
    _user: CurrentUser,
    q: Annotated[str | None, Query(max_length=120)] = None,
    is_active: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
    cursor: str | None = None,
) -> ServicePage:
    page = ctx.catalog.list_services(
        name_contains=q, is_active=is_active, cursor=cursor, limit=limit
    )
    return ServicePage(
        items=[ServiceResponse.from_domain(s) for s in page.items],
        next_cursor=page.next_cursor,
    )


@router.get("/{service_id}")
def get_service(service_id: int, ctx: CtxDep, _user: CurrentUser) -> ServiceResponse:
    return ServiceResponse.from_domain(ctx.catalog.get(service_id))


@router.patch("/{service_id}")
def update_service(
    service_id: int, body: ServiceUpdate, ctx: CtxDep, actor: OwnerUser
) -> ServiceResponse:
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    return ServiceResponse.from_domain(ctx.catalog.update(actor, service_id, changes))


@router.delete("/{service_id}", status_code=204)
def delete_service(service_id: int, ctx: CtxDep, actor: OwnerUser) -> None:
    ctx.catalog.delete(actor, service_id)


@router.put("/{service_id}/subscription")
def subscribe(
    service_id: int, body: SubscriptionUpdate, ctx: CtxDep, user: CurrentUser
) -> SubscriptionResponse:
    sub = ctx.catalog.subscribe(user, service_id, body.notify_on_incident)
    return SubscriptionResponse.from_domain(sub)


@router.delete("/{service_id}/subscription", status_code=204)
def unsubscribe(service_id: int, ctx: CtxDep, user: CurrentUser) -> None:
    ctx.catalog.unsubscribe(user, service_id)
