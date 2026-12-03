import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import httpx

from uptime_monitor.domain.errors import InvalidValueError
from uptime_monitor.domain.models import CheckResult, CheckStatus, Service

Clock = Callable[[], datetime]
Sleep = Callable[[float], Awaitable[None]]


def _utc_now() -> datetime:
    return datetime.now(UTC)


class HttpChecker:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        retries: int = 1,
        backoff_seconds: float = 0.5,
        clock: Clock = _utc_now,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        if retries < 0:
            raise ValueError("retries must be >= 0")
        self._client = client
        self._retries = retries
        self._backoff = backoff_seconds
        self._clock = clock
        self._sleep = sleep

    async def check(self, service: Service) -> CheckResult:
        if service.id is None:
            raise InvalidValueError("service must be persisted before checking")
        service_id = service.id

        error = "unknown error"
        for attempt in range(self._retries + 1):
            started = time.perf_counter()
            try:
                response = await self._client.get(
                    service.url,
                    timeout=service.timeout_seconds,
                    follow_redirects=True,
                )
            except httpx.TimeoutException:
                error = "timeout"
            except (httpx.RequestError, httpx.InvalidURL) as exc:
                error = type(exc).__name__
            else:
                latency_ms = (time.perf_counter() - started) * 1000
                return self._from_response(service_id, service, response, latency_ms)

            if attempt < self._retries:
                await self._sleep(self._backoff * 2**attempt)

        return CheckResult(
            service_id=service_id,
            checked_at=self._clock(),
            status=CheckStatus.DOWN,
            error=error,
        )

    def _from_response(
        self, service_id: int, service: Service, response: httpx.Response, latency_ms: float
    ) -> CheckResult:
        is_up = response.status_code == service.expected_status
        return CheckResult(
            service_id=service_id,
            checked_at=self._clock(),
            status=CheckStatus.UP if is_up else CheckStatus.DOWN,
            http_status=response.status_code,
            latency_ms=latency_ms,
            error=None if is_up else f"unexpected status {response.status_code}",
        )
