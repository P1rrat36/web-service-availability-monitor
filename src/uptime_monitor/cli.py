import asyncio
import json
import logging
import signal
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, NoReturn

import httpx
import typer
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session, sessionmaker

from uptime_monitor.config import get_settings
from uptime_monitor.domain.errors import EmailAlreadyRegisteredError, InvalidValueError
from uptime_monitor.domain.models import Role
from uptime_monitor.logging_setup import configure_logging
from uptime_monitor.security import hash_password
from uptime_monitor.services.cycle import CycleStats, run_cycle
from uptime_monitor.services.monitoring import MonitoringService
from uptime_monitor.services.reports import ReportService, ServiceReport
from uptime_monitor.services.runner import run_forever
from uptime_monitor.sources.http_checker import HttpChecker
from uptime_monitor.storage.database import (
    create_db_engine,
    create_session_factory,
    transaction,
)
from uptime_monitor.storage.repositories import UserRepository
from uptime_monitor.storage.seed import seed as seed_data

USER_AGENT = "uptime-monitor/0.1"


def _resolve_project_root() -> Path:
    here = Path(__file__).resolve()
    for candidate in (*here.parents, Path.cwd().resolve()):
        if (candidate / "alembic.ini").is_file() and (candidate / "migrations").is_dir():
            return candidate
    return here.parents[2] if len(here.parents) > 2 else Path.cwd().resolve()


PROJECT_ROOT = _resolve_project_root()

logger = logging.getLogger("uptime_monitor.cli")
app = typer.Typer(no_args_is_help=True, help="Web service availability monitor.")


def _fail(message: str) -> NoReturn:
    typer.echo(f"error: {message}", err=True)
    raise typer.Exit(code=1)


def _session_factory() -> sessionmaker[Session]:
    return create_session_factory(create_db_engine(get_settings().database_url))


def format_stats(stats: CycleStats) -> str:
    return (
        f"checked={stats.checked} up={stats.up} down={stats.down} "
        f"duplicates={stats.duplicates} skipped={stats.skipped} "
        f"opened={stats.incidents_opened} closed={stats.incidents_closed}"
    )


def _fmt(value: float | None) -> str:
    return "-" if value is None else f"{value:.2f}".rstrip("0").rstrip(".")


def format_report(reports: list[ServiceReport]) -> str:
    header = (
        f"{'service':<28} {'checks':>7} {'fail':>6} {'uptime%':>8} "
        f"{'avg_ms':>8} {'p95_ms':>8} {'inc':>4} {'open':>5}"
    )
    lines = [header, "-" * len(header)]
    for r in reports:
        lines.append(
            f"{r.name[:28]:<28} {r.total_checks:>7} {r.failed_checks:>6} "
            f"{_fmt(r.uptime_percent):>8} {_fmt(r.avg_latency_ms):>8} "
            f"{_fmt(r.p95_latency_ms):>8} {r.incidents_in_period:>4} {r.open_incidents:>5}"
        )
    return "\n".join(lines)


@app.command()
def migrate(revision: Annotated[str, typer.Argument()] = "head") -> None:
    """Apply database migrations."""
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    command.upgrade(config, revision)


@app.command()
def seed(
    services: Annotated[int, typer.Option(min=1, max=5000)] = 40,
    checks_per_service: Annotated[int, typer.Option(min=1, max=5000)] = 250,
) -> None:
    """Fill an empty database with deterministic demo data."""
    try:
        with transaction(_session_factory()) as session:
            stats = seed_data(
                session, service_count=services, checks_per_service=checks_per_service
            )
    except ValueError as exc:
        _fail(str(exc))
    typer.echo(
        f"users={stats.users} services={stats.services} checks={stats.checks} "
        f"incidents={stats.incidents} subscriptions={stats.subscriptions}"
    )


@app.command("create-user")
def create_user(
    email: Annotated[str, typer.Argument()],
    password: Annotated[str, typer.Option(prompt=True, hide_input=True, confirmation_prompt=True)],
    role: Annotated[Role, typer.Option(help="User role.")] = Role.VIEWER,
) -> None:
    """Create a user (the only way to get the first owner besides seeding)."""
    if len(password) < 8:
        _fail("password must be at least 8 characters")
    try:
        with transaction(_session_factory()) as session:
            user = UserRepository(session).add(email.strip().lower(), hash_password(password), role)
    except EmailAlreadyRegisteredError:
        _fail("email is already registered")
    except InvalidValueError as exc:
        _fail(str(exc))
    typer.echo(f"created user id={user.id} email={user.email} role={user.role.value}")


def _log_cycle(stats: CycleStats) -> None:
    logger.info("cycle finished", extra={"fields": asdict(stats)})


async def _collect(
    monitoring: MonitoringService,
    *,
    loop: bool,
    poll_seconds: float,
    max_concurrency: int,
    retries: int,
    transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    limits = httpx.Limits(max_connections=max_concurrency)
    async with httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT}, limits=limits, transport=transport
    ) as client:
        checker = HttpChecker(client, retries=retries)
        if not loop:
            stats = await run_cycle(
                monitoring, checker, now=datetime.now(UTC), max_concurrency=max_concurrency
            )
            typer.echo(format_stats(stats))
            return

        stop = asyncio.Event()
        running = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            running.add_signal_handler(sig, stop.set)
        logger.info("collector started", extra={"fields": {"poll_seconds": poll_seconds}})
        await run_forever(
            monitoring,
            checker,
            poll_seconds=poll_seconds,
            stop=stop,
            max_concurrency=max_concurrency,
            on_cycle=_log_cycle,
        )
        logger.info("collector stopped")


@app.command()
def collect(
    loop: Annotated[bool, typer.Option("--loop", help="Run until interrupted.")] = False,
    poll_seconds: Annotated[float, typer.Option(min=1.0, help="Pause between cycles.")] = 5.0,
    max_concurrency: Annotated[int, typer.Option(min=1, max=500)] = 20,
    retries: Annotated[int, typer.Option(min=0, max=5)] = 1,
) -> None:
    """Check all services that are due. One cycle by default, --loop for a daemon."""
    configure_logging(get_settings().log_level)
    monitoring = MonitoringService(_session_factory())
    asyncio.run(
        _collect(
            monitoring,
            loop=loop,
            poll_seconds=poll_seconds,
            max_concurrency=max_concurrency,
            retries=retries,
        )
    )


@app.command()
def report(
    hours: Annotated[float, typer.Option(min=0.01, help="Report period.")] = 24.0,
    limit: Annotated[int, typer.Option(min=1, max=1000)] = 20,
    as_json: Annotated[bool, typer.Option("--json", help="Machine-readable output.")] = False,
) -> None:
    """Availability summary per service, worst uptime first."""
    until = datetime.now(UTC)
    reports = ReportService(_session_factory()).build(
        since=until - timedelta(hours=hours), until=until, limit=limit
    )
    if as_json:
        typer.echo(json.dumps([asdict(r) for r in reports], ensure_ascii=False, indent=2))
    else:
        typer.echo(format_report(reports))


@app.command()
def serve(
    host: str = "127.0.0.1",
    port: int = 8000,
    reload: bool = False,
) -> None:
    """Run the HTTP API."""
    import uvicorn

    uvicorn.run(
        "uptime_monitor.api.app:create_app", factory=True, host=host, port=port, reload=reload
    )


if __name__ == "__main__":
    app()
