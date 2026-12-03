from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from uptime_monitor.domain.models import CheckResult, CheckStatus, Role
from uptime_monitor.security import hash_password
from uptime_monitor.services.monitoring import MonitoringService
from uptime_monitor.storage.database import transaction
from uptime_monitor.storage.repositories import UserRepository

PASSWORD = "correct-horse-battery"
NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
Headers = dict[str, str]


def make_user(
    client: TestClient, factory: sessionmaker[Session], email: str, role: Role
) -> Headers:
    with transaction(factory) as session:
        UserRepository(session).add(email, hash_password(PASSWORD), role)
    response = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def owner(client: TestClient, session_factory: sessionmaker[Session]) -> Headers:
    return make_user(client, session_factory, "owner@example.com", Role.OWNER)


@pytest.fixture
def other_owner(client: TestClient, session_factory: sessionmaker[Session]) -> Headers:
    return make_user(client, session_factory, "owner2@example.com", Role.OWNER)


@pytest.fixture
def viewer(client: TestClient, session_factory: sessionmaker[Session]) -> Headers:
    return make_user(client, session_factory, "viewer@example.com", Role.VIEWER)


def payload(name: str, **extra: Any) -> dict[str, Any]:
    return {"name": name, "url": f"https://{name}.example.com/health", **extra}


def create_service(client: TestClient, headers: Headers, name: str = "api") -> int:
    response = client.post("/services", json=payload(name), headers=headers)
    assert response.status_code == 201
    return int(response.json()["id"])


def collect(
    client: TestClient, path: str, headers: Headers, **params: Any
) -> tuple[list[dict[str, Any]], int]:
    items: list[dict[str, Any]] = []
    pages = 0
    cursor: str | None = None
    while True:
        query = {**params, **({"cursor": cursor} if cursor else {})}
        body = client.get(path, headers=headers, params=query).json()
        items.extend(body["items"])
        pages += 1
        cursor = body["next_cursor"]
        if cursor is None:
            return items, pages


def test_only_owners_can_create_services(
    client: TestClient, owner: Headers, viewer: Headers
) -> None:
    assert client.post("/services", json=payload("a")).status_code == 401
    assert client.post("/services", json=payload("a"), headers=viewer).status_code == 403
    created = client.post("/services", json=payload("a"), headers=owner)
    assert created.status_code == 201
    assert client.get(f"/services/{created.json()['id']}", headers=viewer).status_code == 200


def test_invalid_and_duplicate_services(client: TestClient, owner: Headers) -> None:
    bad_url = client.post("/services", json=payload("a", url="ftp://x"), headers=owner)
    assert bad_url.status_code == 422

    timeout_over_interval = client.post(
        "/services", json=payload("b", interval_seconds=10, timeout_seconds=30), headers=owner
    )
    assert timeout_over_interval.status_code == 422

    create_service(client, owner, "dup")
    assert client.post("/services", json=payload("dup"), headers=owner).status_code == 409


def test_service_list_pagination_and_filters(client: TestClient, owner: Headers) -> None:
    for i in range(5):
        create_service(client, owner, f"svc{i}")
    create_service(client, owner, "other")

    items, pages = collect(client, "/services", owner, limit=2)
    ids = [item["id"] for item in items]
    assert len(ids) == 6
    assert len(set(ids)) == 6
    assert pages == 3

    filtered, _ = collect(client, "/services", owner, q="svc", limit=2)
    assert len(filtered) == 5

    wildcard, _ = collect(client, "/services", owner, q="%")
    assert wildcard == []

    bad_cursor = client.get("/services", headers=owner, params={"cursor": "garbage"})
    assert bad_cursor.status_code == 422


def test_only_service_owner_can_modify_it(
    client: TestClient, owner: Headers, other_owner: Headers
) -> None:
    service_id = create_service(client, owner)

    foreign = client.patch(f"/services/{service_id}", json={"name": "x"}, headers=other_owner)
    assert foreign.status_code == 403
    assert client.delete(f"/services/{service_id}", headers=other_owner).status_code == 403

    updated = client.patch(
        f"/services/{service_id}", json={"name": "renamed", "is_active": False}, headers=owner
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "renamed"
    assert updated.json()["is_active"] is False

    assert client.delete(f"/services/{service_id}", headers=owner).status_code == 204
    assert client.get(f"/services/{service_id}", headers=owner).status_code == 404


def test_subscription_flow(client: TestClient, owner: Headers, viewer: Headers) -> None:
    service_id = create_service(client, owner)
    url = f"/services/{service_id}/subscription"

    assert client.put(url, json={}, headers=viewer).json()["notify_on_incident"] is True
    assert client.put(url, json={"notify_on_incident": False}, headers=viewer).status_code == 200

    listed = client.get("/subscriptions", headers=viewer).json()
    assert listed == [{"service_id": service_id, "notify_on_incident": False}]
    assert client.get("/subscriptions", headers=owner).json() == []

    assert client.delete(url, headers=viewer).status_code == 204
    assert client.delete(url, headers=viewer).status_code == 404
    assert client.put("/services/999999/subscription", json={}, headers=viewer).status_code == 404


def test_check_and_incident_history(
    client: TestClient,
    session_factory: sessionmaker[Session],
    owner: Headers,
    viewer: Headers,
) -> None:
    service_id = create_service(client, owner)
    monitoring = MonitoringService(session_factory)
    statuses = [CheckStatus.DOWN] * 3 + [CheckStatus.UP] + [CheckStatus.DOWN] * 3
    for minute, status in enumerate(statuses):
        monitoring.record_check(
            CheckResult(
                service_id=service_id,
                checked_at=NOW + timedelta(minutes=minute),
                status=status,
                http_status=200 if status is CheckStatus.UP else None,
            )
        )

    checks, pages = collect(client, f"/services/{service_id}/checks", viewer, limit=3)
    times = [c["checked_at"] for c in checks]
    assert len(checks) == 7
    assert pages == 3
    assert times == sorted(times, reverse=True)

    down, _ = collect(client, f"/services/{service_id}/checks", viewer, status="down")
    assert len(down) == 6

    incidents, _ = collect(client, "/incidents", viewer, service_id=service_id, limit=1)
    assert [i["status"] for i in incidents] == ["open", "closed"]
    assert incidents[1]["duration_seconds"] == 60.0

    closed, _ = collect(client, "/incidents", viewer, status="closed")
    assert len(closed) == 1
    detail = client.get(f"/incidents/{closed[0]['id']}", headers=viewer)
    assert detail.json()["id"] == closed[0]["id"]
    assert client.get("/incidents/999999", headers=viewer).status_code == 404

    naive = client.get("/incidents", headers=viewer, params={"since": "2026-01-01T00:00:00"})
    assert naive.status_code == 422
    unknown = client.get("/services/999999/checks", headers=viewer)
    assert unknown.status_code == 404


def test_role_management(client: TestClient, owner: Headers, viewer: Headers) -> None:
    assert client.get("/users", headers=viewer).status_code == 403

    users = client.get("/users", headers=owner).json()["items"]
    emails = {u["email"]: u for u in users}
    assert set(emails) == {"owner@example.com", "viewer@example.com"}

    assert client.post("/services", json=payload("x"), headers=viewer).status_code == 403
    promote = client.patch(
        f"/users/{emails['viewer@example.com']['id']}/role", json={"role": "owner"}, headers=owner
    )
    assert promote.status_code == 200
    assert client.post("/services", json=payload("x"), headers=viewer).status_code == 201

    own = client.patch(
        f"/users/{emails['owner@example.com']['id']}/role", json={"role": "viewer"}, headers=owner
    )
    assert own.status_code == 403
    missing = client.patch("/users/999999/role", json={"role": "viewer"}, headers=owner)
    assert missing.status_code == 404
