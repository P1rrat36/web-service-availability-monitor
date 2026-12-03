from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from starlette.exceptions import HTTPException as StarletteHTTPException

from uptime_monitor.domain.errors import (
    AuthenticationError,
    DomainError,
    EmailAlreadyRegisteredError,
    IncidentAlreadyOpenError,
    IncidentStateError,
    InvalidValueError,
    NotFoundError,
    PermissionDeniedError,
    ServiceAlreadyExistsError,
)
from uptime_monitor.logging_setup import correlation_id_var

_STATUS_BY_ERROR: tuple[tuple[type[DomainError], int, str], ...] = (
    (AuthenticationError, 401, "Unauthorized"),
    (PermissionDeniedError, 403, "Forbidden"),
    (NotFoundError, 404, "Not Found"),
    (EmailAlreadyRegisteredError, 409, "Conflict"),
    (ServiceAlreadyExistsError, 409, "Conflict"),
    (IncidentAlreadyOpenError, 409, "Conflict"),
    (IncidentStateError, 409, "Conflict"),
    (InvalidValueError, 422, "Unprocessable Entity"),
)


def problem_response(
    status: int,
    title: str,
    detail: str,
    request: Request,
    *,
    errors: list[dict[str, Any]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": "about:blank",
        "title": title,
        "status": status,
        "detail": detail,
        "instance": request.url.path,
    }
    correlation_id = correlation_id_var.get()
    if correlation_id:
        body["correlation_id"] = correlation_id
    if errors:
        body["errors"] = errors
    return JSONResponse(
        body, status_code=status, headers=headers, media_type="application/problem+json"
    )


async def _domain_error_handler(request: Request, exc: Exception) -> Response:
    if not isinstance(exc, DomainError):
        raise exc
    for error_type, status, title in _STATUS_BY_ERROR:
        if isinstance(exc, error_type):
            headers = {"WWW-Authenticate": "Bearer"} if status == 401 else None
            return problem_response(status, title, str(exc), request, headers=headers)
    return problem_response(400, "Bad Request", str(exc), request)


async def _validation_error_handler(request: Request, exc: Exception) -> Response:
    if not isinstance(exc, RequestValidationError):
        raise exc
    errors = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
    return problem_response(
        422, "Unprocessable Entity", "request validation failed", request, errors=errors
    )


async def _http_error_handler(request: Request, exc: Exception) -> Response:
    if not isinstance(exc, StarletteHTTPException):
        raise exc
    return problem_response(
        exc.status_code, "HTTP Error", str(exc.detail), request, headers=dict(exc.headers or {})
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(DomainError, _domain_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(StarletteHTTPException, _http_error_handler)
