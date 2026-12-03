from datetime import UTC, datetime

import httpx
import pytest

from uptime_monitor.domain.errors import InvalidValueError
from uptime_monitor.domain.models import CheckStatus, Service
from uptime_monitor.sources.http_checker import HttpChecker

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
SERVICE = Service(id=1, name="API", url="https://example.com/health")


def build(handler: httpx.MockTransport, *, retries: int = 1) -> tuple[HttpChecker, list[float]]:
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    client = httpx.AsyncClient(transport=handler)
    checker = HttpChecker(client, retries=retries, clock=lambda: NOW, sleep=fake_sleep)
    return checker, sleeps


async def test_expected_status_is_up() -> None:
    checker, _ = build(httpx.MockTransport(lambda r: httpx.Response(200)))
    result = await checker.check(SERVICE)
    assert result.status is CheckStatus.UP
    assert result.http_status == 200
    assert result.latency_ms is not None


async def test_unexpected_status_is_down_without_retry() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(503)

    checker, sleeps = build(httpx.MockTransport(handler))
    result = await checker.check(SERVICE)
    assert result.status is CheckStatus.DOWN
    assert result.http_status == 503
    assert result.error == "unexpected status 503"
    assert len(calls) == 1
    assert sleeps == []


async def test_timeout_then_success_on_retry() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            raise httpx.ConnectTimeout("boom", request=request)
        return httpx.Response(200)

    checker, sleeps = build(httpx.MockTransport(handler))
    result = await checker.check(SERVICE)
    assert result.status is CheckStatus.UP
    assert sleeps == [0.5]


async def test_all_attempts_fail_uses_exponential_backoff() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    checker, sleeps = build(httpx.MockTransport(handler), retries=2)
    result = await checker.check(SERVICE)
    assert result.status is CheckStatus.DOWN
    assert result.error == "ConnectError"
    assert sleeps == [0.5, 1.0]


async def test_unsaved_service_is_rejected() -> None:
    checker, _ = build(httpx.MockTransport(lambda r: httpx.Response(200)))
    with pytest.raises(InvalidValueError):
        await checker.check(Service(name="x", url="https://example.com"))


async def test_redirect_loop_is_down_not_a_crash() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TooManyRedirects("loop", request=request)

    checker, _ = build(httpx.MockTransport(handler), retries=0)
    result = await checker.check(SERVICE)
    assert result.status is CheckStatus.DOWN
    assert result.error == "TooManyRedirects"
