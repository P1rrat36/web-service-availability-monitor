from datetime import UTC, datetime, timedelta

import jwt
from fastapi.testclient import TestClient

from uptime_monitor.config import Settings

CREDENTIALS = {"email": "User@Example.com", "password": "correct-horse-battery"}


def auth_header(client: TestClient) -> dict[str, str]:
    client.post("/auth/register", json=CREDENTIALS)
    token = client.post("/auth/login", json=CREDENTIALS).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_register_creates_viewer_without_leaking_secrets(client: TestClient) -> None:
    response = client.post("/auth/register", json=CREDENTIALS)

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "user@example.com"
    assert body["role"] == "viewer"
    assert "password" not in response.text
    assert "hash" not in response.text


def test_duplicate_registration_returns_conflict(client: TestClient) -> None:
    client.post("/auth/register", json=CREDENTIALS)
    response = client.post("/auth/register", json=CREDENTIALS)

    assert response.status_code == 409
    assert response.headers["content-type"] == "application/problem+json"


def test_short_password_is_rejected_without_echoing_it(client: TestClient) -> None:
    response = client.post("/auth/register", json={"email": "a@example.com", "password": "short"})

    assert response.status_code == 422
    assert response.json()["errors"]
    sanitized = (
        response.text.replace("too_short", "")
        .replace("string_too_short", "")
        .replace("too short", "")
    )
    assert "short" not in sanitized


def test_login_and_me(client: TestClient) -> None:
    response = client.get("/auth/me", headers=auth_header(client))

    assert response.status_code == 200
    assert response.json()["email"] == "user@example.com"


def test_wrong_password_and_unknown_email_look_the_same(client: TestClient) -> None:
    client.post("/auth/register", json=CREDENTIALS)
    wrong = client.post("/auth/login", json={**CREDENTIALS, "password": "wrong-password"})
    unknown = client.post(
        "/auth/login", json={"email": "nobody@example.com", "password": "wrong-password"}
    )

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["detail"] == unknown.json()["detail"]
    assert wrong.headers["www-authenticate"] == "Bearer"


def test_missing_and_garbage_tokens_are_rejected(client: TestClient) -> None:
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_expired_token_is_rejected(client: TestClient, settings: Settings) -> None:
    client.post("/auth/register", json=CREDENTIALS)
    token = jwt.encode(
        {"sub": "1", "exp": datetime.now(UTC) - timedelta(minutes=1)},
        settings.secret_key.get_secret_value(),
        algorithm="HS256",
    )

    response = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 401
