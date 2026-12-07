from fastapi.testclient import TestClient

CREDENTIALS = {"email": "viewer@example.com", "password": "correct-horse-battery"}


def test_availability_report_requires_auth_and_lists_services(
    client: TestClient, service_id: int
) -> None:
    assert client.get("/reports/availability").status_code == 401

    client.post("/auth/register", json=CREDENTIALS)
    token = client.post("/auth/login", json=CREDENTIALS).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    rows = client.get("/reports/availability", headers=headers, params={"hours": 1}).json()

    assert [row["service_id"] for row in rows] == [service_id]
    assert rows[0]["total_checks"] == 0
    assert rows[0]["uptime_percent"] is None
    assert (
        client.get("/reports/availability", headers=headers, params={"hours": 0}).status_code == 422
    )
