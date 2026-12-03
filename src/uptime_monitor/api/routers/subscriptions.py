from fastapi import APIRouter

from uptime_monitor.api.deps import CtxDep, CurrentUser
from uptime_monitor.api.schemas import SubscriptionResponse

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


@router.get("")
def list_subscriptions(ctx: CtxDep, user: CurrentUser) -> list[SubscriptionResponse]:
    return [SubscriptionResponse.from_domain(s) for s in ctx.catalog.list_subscriptions(user)]
