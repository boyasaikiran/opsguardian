"""
Phase 3 schema.

Design principles applied throughout (see chat for the full rationale):
- Child tables (incident_events, recovery_events) instead of repeating
  columns -- avoids 1NF violations.
- MTTR is NEVER stored; it's derived from resolved_at - detected_at at
  query time, so there's exactly one source of truth for those timestamps.
- Enums are enforced at the DB level (native Postgres ENUM types), not
  just checked in application code -- a malformed status can't be written
  even by a raw SQL script or a bug in a different service.
"""
import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Column,
    String,
    DateTime,
    Text,
    Enum,
    ForeignKey,
    Index,
    Float,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import relationship

from app.db.database import Base, engine


def _uuid_column():
    # Use native UUID on Postgres, fall back to String on SQLite (dev mode)
    if engine.dialect.name == "postgresql":
        return Column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    return Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))


def _uuid_fk(target: str):
    if engine.dialect.name == "postgresql":
        return Column(PG_UUID(as_uuid=True), ForeignKey(target), nullable=False)
    return Column(String, ForeignKey(target), nullable=False)


class Order(Base):
    __tablename__ = "orders"

    id = _uuid_column()
    status = Column(String, nullable=False, default="pending")  # pending|paid|failed|shipped
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class IncidentSeverity(str, enum.Enum):
    SEV1 = "SEV1"  # full outage
    SEV2 = "SEV2"  # major degradation
    SEV3 = "SEV3"  # minor degradation
    SEV4 = "SEV4"  # cosmetic / low impact


class IncidentStatus(str, enum.Enum):
    OPEN = "open"
    INVESTIGATING = "investigating"
    MITIGATED = "mitigated"
    RESOLVED = "resolved"


class Incident(Base):
    __tablename__ = "incidents"

    id = _uuid_column()
    service = Column(String, nullable=False)
    severity = Column(Enum(IncidentSeverity, name="incident_severity"), nullable=False)
    status = Column(
        Enum(IncidentStatus, name="incident_status"),
        nullable=False,
        default=IncidentStatus.OPEN,
    )
    description = Column(Text, nullable=False)
    owner = Column(String, nullable=True)
    root_cause = Column(Text, nullable=True)

    detected_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    resolved_at = Column(DateTime, nullable=True)

    events = relationship("IncidentEvent", back_populates="incident", cascade="all, delete-orphan")
    recovery_actions = relationship("RecoveryEvent", back_populates="incident", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_incidents_status", "status"),
        Index("ix_incidents_service", "service"),
        Index("ix_incidents_detected_at", "detected_at"),
    )

    @property
    def mttr_seconds(self):
        """Derived, not stored -- see module docstring."""
        if self.resolved_at is None:
            return None
        return (self.resolved_at - self.detected_at).total_seconds()


class IncidentEvent(Base):
    """Timeline entries: status changes and free-text notes on an incident."""

    __tablename__ = "incident_events"

    id = _uuid_column()
    incident_id = _uuid_fk("incidents.id")
    note = Column(Text, nullable=False)
    new_status = Column(Enum(IncidentStatus, name="incident_status_event"), nullable=True)
    created_by = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    incident = relationship("Incident", back_populates="events")

    __table_args__ = (Index("ix_incident_events_incident_id", "incident_id"),)


class RecoveryEvent(Base):
    """Concrete recovery actions taken against an incident (Phase 6 will
    populate these from the failure-simulation + recovery scripts)."""

    __tablename__ = "recovery_events"

    id = _uuid_column()
    incident_id = _uuid_fk("incidents.id")
    action = Column(String, nullable=False)  # e.g. "restarted service", "scaled db pool"
    outcome = Column(String, nullable=False)  # success | failed | partial
    performed_by = Column(String, nullable=True)
    performed_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    incident = relationship("Incident", back_populates="recovery_actions")

    __table_args__ = (Index("ix_recovery_events_incident_id", "incident_id"),)


class MetricsSnapshot(Base):
    """Periodic point-in-time snapshots of key metrics, persisted to
    Postgres for long-term/historical queries that outlive Prometheus's
    retention window (Prometheus itself is the live source of truth)."""

    __tablename__ = "metrics_snapshots"

    id = _uuid_column()
    service = Column(String, nullable=False)
    metric_name = Column(String, nullable=False)
    value = Column(Float, nullable=False)
    recorded_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index("ix_metrics_snapshots_service_recorded_at", "service", "recorded_at"),
    )
