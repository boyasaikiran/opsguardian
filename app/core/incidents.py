"""
Incident lifecycle logic, kept separate from the router so it can be
reused by both the /incidents API (human-driven) and the /chaos router
(automated: a triggered failure opens a real incident, clearing it
resolves one). This is the "closing the loop" piece the Phase 1
architecture diagram promised.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from app.db.models import Incident, IncidentStatus, IncidentSeverity
from app.core.metrics import active_incidents

# Not every transition makes sense. Notably: you CAN go from RESOLVED back
# to INVESTIGATING (a regression / incorrectly-closed incident is a real
# thing), but you can't jump straight from RESOLVED to OPEN or MITIGATED --
# reopening always goes through investigation first.
ALLOWED_TRANSITIONS = {
    IncidentStatus.OPEN: {IncidentStatus.INVESTIGATING, IncidentStatus.MITIGATED, IncidentStatus.RESOLVED},
    IncidentStatus.INVESTIGATING: {IncidentStatus.MITIGATED, IncidentStatus.RESOLVED, IncidentStatus.OPEN},
    IncidentStatus.MITIGATED: {IncidentStatus.RESOLVED, IncidentStatus.INVESTIGATING},
    IncidentStatus.RESOLVED: {IncidentStatus.INVESTIGATING},
}


def open_incident(
    db: Session,
    service: str,
    severity: IncidentSeverity,
    description: str,
    owner: Optional[str] = None,
) -> Incident:
    incident = Incident(service=service, severity=severity, description=description, owner=owner)
    db.add(incident)
    db.commit()
    db.refresh(incident)
    active_incidents.labels(severity=severity.value).inc()
    return incident


def open_incident_if_not_exists(
    db: Session,
    service: str,
    severity: IncidentSeverity,
    description: str,
) -> Incident:
    """Used by chaos auto-triggers so re-toggling the same failure mode
    doesn't spawn duplicate incidents for the same ongoing problem."""
    existing = (
        db.query(Incident)
        .filter(
            Incident.service == service,
            Incident.status != IncidentStatus.RESOLVED,
            Incident.description.contains(description),
        )
        .first()
    )
    if existing:
        return existing
    return open_incident(db, service, severity, description)


def transition_status(db: Session, incident: Incident, new_status: IncidentStatus) -> Incident:
    if new_status == incident.status:
        return incident

    allowed = ALLOWED_TRANSITIONS.get(incident.status, set())
    if new_status not in allowed:
        raise ValueError(
            f"Cannot transition incident from '{incident.status.value}' to '{new_status.value}'"
        )

    was_resolved = incident.status == IncidentStatus.RESOLVED
    becomes_resolved = new_status == IncidentStatus.RESOLVED

    if becomes_resolved and not was_resolved:
        active_incidents.labels(severity=incident.severity.value).dec()
        incident.resolved_at = datetime.utcnow()
    elif was_resolved and not becomes_resolved:
        # Reopened: the gauge needs to count it as active again.
        active_incidents.labels(severity=incident.severity.value).inc()
        incident.resolved_at = None

    incident.status = new_status
    db.commit()
    db.refresh(incident)
    return incident


def auto_resolve_matching(db: Session, service: str, description_contains: str, root_cause: str):
    """Used by chaos auto-triggers when a failure mode is turned off."""
    incidents = (
        db.query(Incident)
        .filter(
            Incident.service == service,
            Incident.status != IncidentStatus.RESOLVED,
            Incident.description.contains(description_contains),
        )
        .all()
    )
    for incident in incidents:
        transition_status(db, incident, IncidentStatus.RESOLVED)
        incident.root_cause = root_cause
        db.commit()
    return incidents
