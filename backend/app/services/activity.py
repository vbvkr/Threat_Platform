"""One place that records analyst actions, which form the history of alerts, rules and cases."""

from typing import Any

from sqlalchemy.orm import Session

from app.models import ActivityEvent


def record(session: Session, category: str, action: str, title: str, *, severity: str | None = None,
           details: dict[str, Any] | None = None, alert_id=None, case_id=None, rule_id=None) -> ActivityEvent:
    """Add the event to the caller's transaction, so a change and its history are stored together or not at all."""
    event = ActivityEvent(category=category, action=action, title=title[:300], severity=severity, details=details or {},
                          alert_id=alert_id, case_id=case_id, rule_id=rule_id)
    session.add(event)
    return event
