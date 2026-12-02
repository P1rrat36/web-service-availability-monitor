from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from uptime_monitor.services.auth import AuthService
from uptime_monitor.services.monitoring import MonitoringService


@dataclass(frozen=True, slots=True)
class AppContext:
    session_factory: sessionmaker[Session]
    auth: AuthService
    monitoring: MonitoringService
