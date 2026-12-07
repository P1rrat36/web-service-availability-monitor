from dataclasses import dataclass

from sqlalchemy.orm import Session, sessionmaker

from uptime_monitor.services.auth import AuthService
from uptime_monitor.services.catalog import ServiceCatalog
from uptime_monitor.services.history import HistoryService
from uptime_monitor.services.monitoring import MonitoringService
from uptime_monitor.services.reports import ReportService
from uptime_monitor.services.users import UserService


@dataclass(frozen=True, slots=True)
class AppContext:
    session_factory: sessionmaker[Session]
    auth: AuthService
    monitoring: MonitoringService
    catalog: ServiceCatalog
    history: HistoryService
    users: UserService
    reports: ReportService
