from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from uptime_monitor.api.deps import CtxDep
from uptime_monitor.api.errors import problem_response
from uptime_monitor.storage.database import transaction

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/readyz", response_model=None)
def readyz(ctx: CtxDep, request: Request) -> dict[str, str] | JSONResponse:
    try:
        with transaction(ctx.session_factory) as session:
            session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return problem_response(503, "Service Unavailable", "database is not reachable", request)
    return {"status": "ready"}
