from datetime import datetime
from typing import Optional, List

from pydantic import BaseModel, ConfigDict

from app.db.models import IncidentSeverity, IncidentStatus


class IncidentCreate(BaseModel):
    service: str
    severity: IncidentSeverity
    description: str
    owner: Optional[str] = None


class IncidentPatch(BaseModel):
    owner: Optional[str] = None
    root_cause: Optional[str] = None


class IncidentEventCreate(BaseModel):
    note: str
    new_status: Optional[IncidentStatus] = None


class IncidentEventOut(BaseModel):
    id: str
    incident_id: str
    note: str
    new_status: Optional[IncidentStatus]
    created_by: Optional[str]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RecoveryEventCreate(BaseModel):
    action: str
    outcome: str  # success | failed | partial
    performed_by: Optional[str] = None


class RecoveryEventOut(BaseModel):
    id: str
    incident_id: str
    action: str
    outcome: str
    performed_by: Optional[str]
    performed_at: datetime

    model_config = ConfigDict(from_attributes=True)


class IncidentOut(BaseModel):
    id: str
    service: str
    severity: IncidentSeverity
    status: IncidentStatus
    description: str
    owner: Optional[str]
    root_cause: Optional[str]
    detected_at: datetime
    resolved_at: Optional[datetime]
    mttr_seconds: Optional[float] = None
    events: List[IncidentEventOut] = []
    recovery_actions: List[RecoveryEventOut] = []

    model_config = ConfigDict(from_attributes=True)
