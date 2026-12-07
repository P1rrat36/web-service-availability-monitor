from datetime import timedelta

from fastapi import FastAPI
from sqlalchemy.orm import Session, sessionmaker

from uptime_monitor.api.context import AppContext
from uptime_monitor.api.errors import register_error_handlers
from uptime_monitor.api.middleware import correlation_middleware
from uptime_monitor.api.routers import (
    auth,
    health,
    history,
    reports,
    services,
    subscriptions,
    users,
)
from uptime_monitor.api.ui import mount_ui
from uptime_monitor.config import Settings, get_settings
from uptime_monitor.logging_setup import configure_logging
from uptime_monitor.services.auth import AuthService
from uptime_monitor.services.catalog import ServiceCatalog
from uptime_monitor.services.history import HistoryService
from uptime_monitor.services.monitoring import MonitoringService
from uptime_monitor.services.reports import ReportService
from uptime_monitor.services.users import UserService
from uptime_monitor.storage.database import create_db_engine, create_session_factory


def create_app(
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    if session_factory is None:
        session_factory = create_session_factory(create_db_engine(settings.database_url))

    app = FastAPI(title="Uptime Monitor API", version="0.1.0")
    app.state.ctx = AppContext(
        session_factory=session_factory,
        auth=AuthService(
            session_factory,
            settings.secret_key.get_secret_value(),
            timedelta(minutes=settings.access_token_ttl_minutes),
        ),
        monitoring=MonitoringService(session_factory),
        catalog=ServiceCatalog(session_factory),
        history=HistoryService(session_factory),
        reports=ReportService(session_factory),
        users=UserService(session_factory),
    )
    app.middleware("http")(correlation_middleware)
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(services.router)
    app.include_router(subscriptions.router)
    app.include_router(history.router)
    app.include_router(reports.router)
    app.include_router(users.router)
    mount_ui(app)
    return app
