import asyncio
from datetime import UTC, datetime, timedelta

import httpx
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from uptime_monitor.domain.models import Role
from uptime_monitor.security import hash_password
from uptime_monitor.services.cycle import CycleStats, run_cycle
from uptime_monitor.services.monitoring import MonitoringService
from uptime_monitor.services.reports import ReportService
from uptime_monitor.sources.http_checker import HttpChecker
from uptime_monitor.storage.database import transaction
from uptime_monitor.storage.repositories import UserRepository

PASSWORD = "correct-horse-battery"
START = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


class Target:
    """A fake monitored website that can be switched on and off."""

    def __init__(self) -> None:
        self.healthy = True

    def __call__(self, request: httpx.Request) -> httpx.Response:
        return httpx.Response(200 if self.healthy else 503)


async def run_one_cycle(monitoring: MonitoringService, target: Target, now: datetime) -> CycleStats:
    async with httpx.AsyncClient(transport=httpx.MockTransport(target)) as http:
        checker = HttpChecker(http, retries=0, clock=lambda: now)
        return await run_cycle(monitoring, checker, now=now)


def test_outage_is_detected_and_resolved_end_to_end(
    client: TestClient, session_factory: sessionmaker[Session]
) -> None:
    with transaction(session_factory) as session:
        UserRepository(session).add("owner@example.com", hash_password(PASSWORD), Role.OWNER)
    login = client.post("/auth/login", json={"email": "owner@example.com", "password": PASSWORD})
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    created = client.post(
        "/services",
        headers=headers,
        json={
            "name": "shop",
            "url": "https://shop.example.com/health",
            "interval_seconds": 5,
            "timeout_seconds": 2,
            "failure_threshold": 3,
        },
    )
    assert created.status_code == 201
    service_id = created.json()["id"]

    monitoring = MonitoringService(session_factory)
    target = Target()
    opened: list[int] = []
    closed: list[int] = []
    healthy_plan = [True, True, False, False, False, True]  # one cycle every 5 seconds

    for step, healthy in enumerate(healthy_plan):
        target.healthy = healthy
        now = START + timedelta(seconds=5 * step)
        stats = asyncio.run(run_one_cycle(monitoring, target, now))
        assert stats.checked == 1
        opened.append(stats.incidents_opened)
        closed.append(stats.incidents_closed)

    assert opened == [0, 0, 0, 0, 1, 0]
    assert closed == [0, 0, 0, 0, 0, 1]

    incidents = client.get("/incidents", headers=headers, params={"service_id": service_id}).json()[
        "items"
    ]
    assert len(incidents) == 1
    assert incidents[0]["status"] == "closed"
    assert incidents[0]["duration_seconds"] == 5.0

    down = client.get(
        f"/services/{service_id}/checks", headers=headers, params={"status": "down"}
    ).json()["items"]
    assert len(down) == 3

    report = ReportService(session_factory).build(
        since=START - timedelta(hours=1), until=START + timedelta(hours=1), limit=5
    )
    assert report[0].uptime_percent == 50.0
