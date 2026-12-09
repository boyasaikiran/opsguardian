from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db.models import Incident, IncidentEvent, RecoveryEvent, IncidentStatus
from app.schemas.incidents import (
    IncidentCreate,
    IncidentOut,
    IncidentPatch,
    IncidentEventCreate,
    IncidentEventOut,
    RecoveryEventCreate,
    RecoveryEventOut,
)
from app.core.incidents import open_incident, transition_status
from app.core.logging import get_logger

router = APIRouter(prefix="/incidents", tags=["incidents"])
logger = get_logger("incidents")


def _get_or_404(db: Session, incident_id: str) -> Incident:
    incident = db.query(Incident).filter(Incident.id == incident_id).first()
    if incident is None:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")
    return incident


@router.post("", response_model=IncidentOut, status_code=201)
def create_incident(body: IncidentCreate, db: Session = Depends(get_db)):
    incident = open_incident(
        db, service=body.service, severity=body.severity, description=body.description, owner=body.owner
    )
    logger.warning(
        "incident_opened",
        extra={"_extra_incident_id": incident.id, "_extra_severity": incident.severity.value},
    )
    return incident


@router.get("", response_model=list[IncidentOut])
def list_incidents(
    status: Optional[IncidentStatus] = None,
    service: Optional[str] = None,
    db: Session = Depends(get_db),
):
    query = db.query(Incident)
    if status is not None:
        query = query.filter(Incident.status == status)
    if service is not None:
        query = query.filter(Incident.service == service)
    return query.order_by(Incident.detected_at.desc()).limit(200).all()


@router.get("/{incident_id}", response_model=IncidentOut)
def get_incident(incident_id: str, db: Session = Depends(get_db)):
    return _get_or_404(db, incident_id)


@router.patch("/{incident_id}", response_model=IncidentOut)
def patch_incident(incident_id: str, body: IncidentPatch, db: Session = Depends(get_db)):
    incident = _get_or_404(db, incident_id)
    if body.owner is not None:
        incident.owner = body.owner
    if body.root_cause is not None:
        incident.root_cause = body.root_cause
    db.commit()
    db.refresh(incident)
    return incident


@router.post("/{incident_id}/events", response_model=IncidentEventOut, status_code=201)
def add_incident_event(incident_id: str, body: IncidentEventCreate, db: Session = Depends(get_db)):
    """Adds a timeline entry: a note, and optionally a status transition
    in the same call (this mirrors how real incident trackers work --
    you rarely change status without leaving a note explaining why)."""
    incident = _get_or_404(db, incident_id)

    if body.new_status is not None:
        try:
            transition_status(db, incident, body.new_status)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))

    event = IncidentEvent(incident_id=incident_id, note=body.note, new_status=body.new_status)
    db.add(event)
    db.commit()
    db.refresh(event)

    logger.info(
        "incident_event_added",
        extra={"_extra_incident_id": incident_id, "_extra_new_status": body.new_status},
    )
    return event


@router.post("/{incident_id}/recovery", response_model=RecoveryEventOut, status_code=201)
def add_recovery_event(incident_id: str, body: RecoveryEventCreate, db: Session = Depends(get_db)):
    _get_or_404(db, incident_id)

    event = RecoveryEvent(
        incident_id=incident_id,
        action=body.action,
        outcome=body.outcome,
        performed_by=body.performed_by,
    )
    db.add(event)
    db.commit()
    db.refresh(event)

    logger.info(
        "recovery_action_recorded",
        extra={"_extra_incident_id": incident_id, "_extra_outcome": body.outcome},
    )
    return event
