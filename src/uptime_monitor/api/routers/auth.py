from fastapi import APIRouter

from uptime_monitor.api.deps import CtxDep, CurrentUser
from uptime_monitor.api.schemas import LoginRequest, RegisterRequest, TokenResponse, UserResponse

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=201)
def register(body: RegisterRequest, ctx: CtxDep) -> UserResponse:
    user = ctx.auth.register(body.email, body.password.get_secret_value())
    return UserResponse.from_domain(user)


@router.post("/login")
def login(body: LoginRequest, ctx: CtxDep) -> TokenResponse:
    token = ctx.auth.login(body.email, body.password.get_secret_value())
    return TokenResponse(access_token=token, expires_in=ctx.auth.token_ttl_seconds)


@router.get("/me")
def me(user: CurrentUser) -> UserResponse:
    return UserResponse.from_domain(user)
