import asyncio
import json
from collections.abc import Iterator

import httpx
import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker
from typer.testing import CliRunner

from uptime_monitor.cli import _collect, app, format_report
from uptime_monitor.config import get_settings
from uptime_monitor.services.monitoring import MonitoringService
from uptime_monitor.services.reports import ServiceReport

runner = CliRunner()


@pytest.fixture
def cli_env(
    monkeypatch: pytest.MonkeyPatch,
    engine: Engine,
    session_factory: sessionmaker[Session],
) -> Iterator[None]:
    monkeypatch.setenv("DATABASE_URL", engine.url.render_as_string(hide_password=False))
    monkeypatch.setenv("SECRET_KEY", "test-secret-key-test-secret-key-0123456789")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_seed_then_report_json(cli_env: None) -> None:
    seeded = runner.invoke(app, ["seed", "--services", "3", "--checks-per-service", "40"])
    assert seeded.exit_code == 0, seeded.output

    again = runner.invoke(app, ["seed"])
    assert again.exit_code == 1

    result = runner.invoke(app, ["report", "--hours", "2", "--json"])
    assert result.exit_code == 0, result.output
    rows = json.loads(result.stdout)
    assert len(rows) == 3
    assert all(row["total_checks"] == 40 for row in rows)
    assert {"service_id", "name", "uptime_percent"} <= rows[0].keys()


def test_create_user_and_duplicate(cli_env: None) -> None:
    args = [
        "create-user",
        "Boss@Example.com",
        "--password",
        "long-password-1",
        "--role",
        "owner",
    ]
    created = runner.invoke(app, args)
    assert created.exit_code == 0, created.output
    assert "boss@example.com" in created.output
    assert "role=owner" in created.output

    duplicate = runner.invoke(app, args)
    assert duplicate.exit_code == 1
    assert "already registered" in duplicate.output

    short = runner.invoke(app, ["create-user", "x@example.com", "--password", "short"])
    assert short.exit_code == 1


def test_format_report_is_aligned_and_marks_missing_values() -> None:
    reports = [
        ServiceReport(1, "api", 200, 1, 99.5, 120.0, 340.5, 1, 0),
        ServiceReport(2, "idle", 0, 0, None, None, None, 0, 0),
    ]

    text = format_report(reports)
    lines = text.splitlines()

    assert "uptime%" in lines[0]
    assert "99.5" in lines[2]
    assert "340.5" in lines[2]
    assert lines[3].split()[3] == "-"


def test_collect_once_runs_one_cycle(
    cli_env: None,
    session_factory: sessionmaker[Session],
    service_id: int,
    capsys: pytest.CaptureFixture[str],
) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200))

    asyncio.run(
        _collect(
            MonitoringService(session_factory),
            loop=False,
            poll_seconds=1.0,
            max_concurrency=5,
            retries=0,
            transport=transport,
        )
    )

    assert "checked=1 up=1" in capsys.readouterr().out
