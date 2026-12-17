from datetime import datetime

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.db import TZ, Base


class Encounter(Base):
    __tablename__ = "encounters"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    appointment_id: Mapped[str | None] = mapped_column(String(40), unique=True)
    patient_id: Mapped[str] = mapped_column(String(40), index=True)
    doctor_id: Mapped[str] = mapped_column(String(20), index=True)
    department: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(12), default="waiting")
    checked_in_at: Mapped[datetime] = mapped_column(TZ)
    started_at: Mapped[datetime | None] = mapped_column(TZ)
    closed_at: Mapped[datetime | None] = mapped_column(TZ)


class Note(Base):
    """Each amendment is a new version, so earlier versions are never lost."""
    __tablename__ = "notes"
    __table_args__ = (UniqueConstraint("encounter_id", "version"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    complaints: Mapped[str] = mapped_column(Text)
    diagnosis: Mapped[str] = mapped_column(Text)
    plan: Mapped[str] = mapped_column(Text)
    amendment_reason: Mapped[str | None] = mapped_column(String(200))
    author: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(TZ)


class Vitals(Base):
    __tablename__ = "vitals"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    temperature_c: Mapped[float] = mapped_column(Float)
    pulse: Mapped[int] = mapped_column(Integer)
    systolic: Mapped[int] = mapped_column(Integer)
    diastolic: Mapped[int] = mapped_column(Integer)
    respiratory_rate: Mapped[int] = mapped_column(Integer)
    spo2: Mapped[int] = mapped_column(Integer)
    recorded_by: Mapped[str] = mapped_column(String(60))
    recorded_at: Mapped[datetime] = mapped_column(TZ)


class Allergy(Base):
    __tablename__ = "allergies"
    __table_args__ = (UniqueConstraint("patient_id", "substance"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(40), index=True)
    substance: Mapped[str] = mapped_column(String(60))
    severity: Mapped[str] = mapped_column(String(12))


class OrderRecord(Base):
    __tablename__ = "lab_orders"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    patient_id: Mapped[str] = mapped_column(String(40), index=True)
    doctor_id: Mapped[str] = mapped_column(String(20))
    tests: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(TZ)


class ResultReference(Base):
    """Pointer to a result owned by the Lab service; the value itself stays there."""
    __tablename__ = "result_references"
    result_ref: Mapped[str] = mapped_column(String(40), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(40), index=True)
    test: Mapped[str] = mapped_column(String(20))
    abnormal: Mapped[bool] = mapped_column(Boolean)
    received_at: Mapped[datetime] = mapped_column(TZ)


class Prescription(Base):
    __tablename__ = "prescriptions"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    patient_id: Mapped[str] = mapped_column(String(40), index=True)
    doctor_id: Mapped[str] = mapped_column(String(20))
    items: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(12), default="issued")
    created_at: Mapped[datetime] = mapped_column(TZ)


class Document(Base):
    """Encounter and discharge summaries. A draft has no effect until a doctor approves it."""
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(40), index=True)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10), default="draft")
    content: Mapped[str] = mapped_column(Text)
    sources: Mapped[list] = mapped_column(JSON)
    ai_generated: Mapped[bool] = mapped_column(Boolean)
    created_by: Mapped[str] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(TZ)
    reviewed_by: Mapped[str | None] = mapped_column(String(60))
    reviewed_at: Mapped[datetime | None] = mapped_column(TZ)


class TriageNote(Base):
    """Urgency accepted by the nurse, with the agent's suggestion kept for comparison."""
    __tablename__ = "triage_notes"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    urgency: Mapped[str] = mapped_column(String(12))
    department: Mapped[str] = mapped_column(String(40))
    reasons: Mapped[list] = mapped_column(JSON)
    suggested_urgency: Mapped[str | None] = mapped_column(String(12))
    recorded_by: Mapped[str] = mapped_column(String(60))
    recorded_at: Mapped[datetime] = mapped_column(TZ)


class AdmissionReference(Base):
    __tablename__ = "admission_references"
    admission_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(40), index=True)
    ward: Mapped[str] = mapped_column(String(40))
    admitted_at: Mapped[datetime] = mapped_column(TZ)
    discharged_at: Mapped[datetime | None] = mapped_column(TZ)
