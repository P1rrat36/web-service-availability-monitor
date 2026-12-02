from fastapi import FastAPI
from fastapi.testclient import TestClient


def test_healthz_and_readyz(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").json() == {"status": "ready"}


def test_correlation_id_is_generated_and_echoed(client: TestClient) -> None:
    generated = client.get("/healthz").headers["x-correlation-id"]
    assert len(generated) == 32

    echoed = client.get("/healthz", headers={"X-Correlation-ID": "trace-12345678"})
    assert echoed.headers["x-correlation-id"] == "trace-12345678"

    replaced = client.get("/healthz", headers={"X-Correlation-ID": "bad id\nwith newline"})
    assert replaced.headers["x-correlation-id"] != "bad id\nwith newline"


def test_unknown_route_returns_problem_json(client: TestClient) -> None:
    response = client.get("/nope")
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["status"] == 404
    assert response.json()["correlation_id"] == response.headers["x-correlation-id"]


def test_unhandled_error_hides_internals(app: FastAPI) -> None:
    def boom() -> None:
        raise RuntimeError("secret internals")

    app.add_api_route("/boom", boom)
    with TestClient(app) as test_client:
        response = test_client.get("/boom")

    assert response.status_code == 500
    assert "secret internals" not in response.text
    assert response.headers["content-type"] == "application/problem+json"
    assert response.headers["x-correlation-id"]
