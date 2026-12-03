from typing import Annotated

from fastapi import APIRouter, Query

from uptime_monitor.api.deps import CtxDep, OwnerUser
from uptime_monitor.api.schemas import RoleUpdate, UserPage, UserResponse
from uptime_monitor.pagination import MAX_LIMIT

router = APIRouter(prefix="/users", tags=["users"])


@router.get("")
def list_users(
    ctx: CtxDep,
    _owner: OwnerUser,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
    cursor: str | None = None,
) -> UserPage:
    page = ctx.users.list_users(cursor=cursor, limit=limit)
    return UserPage(
        items=[UserResponse.from_domain(u) for u in page.items],
        next_cursor=page.next_cursor,
    )


@router.patch("/{user_id}/role")
def change_role(user_id: int, body: RoleUpdate, ctx: CtxDep, actor: OwnerUser) -> UserResponse:
    return UserResponse.from_domain(ctx.users.change_role(actor, user_id, body.role))
