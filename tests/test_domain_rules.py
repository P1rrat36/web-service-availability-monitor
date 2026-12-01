from datetime import UTC, datetime, timedelta

import pytest

from uptime_monitor.domain.models import CheckResult, CheckStatus, Incident
from uptime_monitor.domain.rules import IncidentAction, decide_incident_action

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)


def make_checks(*statuses: CheckStatus) -> list[CheckResult]:
    """Build checks from newest to oldest."""
    return [
        CheckResult(
            service_id=1,
            checked_at=NOW - timedelta(minutes=i),
            status=s,
            http_status=200 if s is CheckStatus.UP else None,
        )
        for i, s in enumerate(statuses)
    ]


UP, DOWN = CheckStatus.UP, CheckStatus.DOWN
OPEN_INCIDENT = Incident(service_id=1, opened_at=NOW - timedelta(minutes=10))


@pytest.mark.parametrize(
    ("incident", "checks", "expected"),
    [
        (None, [], IncidentAction.NONE),
        (None, [DOWN, DOWN], IncidentAction.NONE),
        (None, [DOWN, DOWN, DOWN], IncidentAction.OPEN),
        (None, [DOWN, DOWN, UP, DOWN], IncidentAction.NONE),
        (None, [UP, DOWN, DOWN, DOWN], IncidentAction.NONE),
        (None, [DOWN, DOWN, DOWN, DOWN, UP], IncidentAction.OPEN),
        (OPEN_INCIDENT, [DOWN, DOWN, DOWN], IncidentAction.NONE),
        (OPEN_INCIDENT, [UP, DOWN, DOWN], IncidentAction.CLOSE),
        (OPEN_INCIDENT, [], IncidentAction.NONE),
    ],
)
def test_decide_incident_action(
    incident: Incident | None, checks: list[CheckStatus], expected: IncidentAction
) -> None:
    result = decide_incident_action(incident, make_checks(*checks), failure_threshold=3)
    assert result is expected
