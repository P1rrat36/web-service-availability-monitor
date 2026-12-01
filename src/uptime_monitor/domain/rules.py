from collections.abc import Sequence
from enum import StrEnum

from uptime_monitor.domain.models import CheckResult, CheckStatus, Incident


class IncidentAction(StrEnum):
    NONE = "none"
    OPEN = "open"
    CLOSE = "close"


def decide_incident_action(
    open_incident: Incident | None,
    recent_checks: Sequence[CheckResult],
    failure_threshold: int,
) -> IncidentAction:
    """Decide what to do with the incident of a service.

    recent_checks must be ordered from newest to oldest.
    An incident opens after `failure_threshold` consecutive DOWN checks
    and closes on the first UP check. At most one incident is open per service.
    """
    if not recent_checks:
        return IncidentAction.NONE

    if open_incident is not None:
        if recent_checks[0].status is CheckStatus.UP:
            return IncidentAction.CLOSE
        return IncidentAction.NONE

    window = recent_checks[:failure_threshold]
    if len(window) == failure_threshold and all(c.status is CheckStatus.DOWN for c in window):
        return IncidentAction.OPEN
    return IncidentAction.NONE
