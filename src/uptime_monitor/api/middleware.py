import logging
import re
import time
from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import Request, Response

from uptime_monitor.api.errors import problem_response
from uptime_monitor.logging_setup import correlation_id_var

logger = logging.getLogger("uptime_monitor.api")

HEADER = "X-Correlation-ID"
_VALID_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")


async def correlation_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    incoming = request.headers.get(HEADER, "")
    correlation_id = incoming if _VALID_ID.fullmatch(incoming) else uuid4().hex
    token = correlation_id_var.set(correlation_id)
    started = time.perf_counter()
    try:
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("unhandled error", extra={"fields": {"path": request.url.path}})
            response = problem_response(
                500, "Internal Server Error", "unexpected server error", request
            )
        response.headers[HEADER] = correlation_id
        logger.info(
            "request",
            extra={
                "fields": {
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                }
            },
        )
        return response
    finally:
        correlation_id_var.reset(token)
