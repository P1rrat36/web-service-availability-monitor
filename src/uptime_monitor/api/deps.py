from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from uptime_monitor.api.context import AppContext
from uptime_monitor.domain.errors import AuthenticationError, PermissionDeniedError
from uptime_monitor.domain.models import Role, User

_bearer = HTTPBearer(auto_error=False)


def get_ctx(request: Request) -> AppContext:
    ctx: AppContext = request.app.state.ctx
    return ctx


CtxDep = Annotated[AppContext, Depends(get_ctx)]


def current_user(
    ctx: CtxDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None:
        raise AuthenticationError("missing bearer token")
    return ctx.auth.authenticate(credentials.credentials)


CurrentUser = Annotated[User, Depends(current_user)]


def require_role(*roles: Role) -> Callable[[User], User]:
    def checker(user: CurrentUser) -> User:
        if user.role not in roles:
            raise PermissionDeniedError("insufficient permissions")
        return user

    return checker


OwnerUser = Annotated[User, Depends(require_role(Role.OWNER))]
