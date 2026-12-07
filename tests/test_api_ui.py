from fastapi.testclient import TestClient


def test_root_redirects_to_ui(client: TestClient) -> None:
    response = client.get("/", follow_redirects=False)

    assert response.status_code == 307
    assert response.headers["location"] == "/ui/"


def test_ui_is_served_with_strict_csp_and_no_html_injection(client: TestClient) -> None:
    page = client.get("/ui/")
    assert page.status_code == 200
    assert "Uptime Monitor" in page.text

    csp = page.headers["content-security-policy"]
    assert "script-src 'self'" in csp
    assert "unsafe-inline" not in csp

    script = client.get("/ui/app.js")
    assert script.status_code == 200
    assert "innerHTML" not in script.text
