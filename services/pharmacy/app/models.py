from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from common.db import TZ, Base


class Drug(Base):
    __tablename__ = "drugs"
    __table_args__ = (CheckConstraint("stock >= 0", name="ck_stock_not_negative"),)
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    category: Mapped[str] = mapped_column(String(40))
    strength: Mapped[str] = mapped_column(String(20))
    unit_price: Mapped[float] = mapped_column(Float)
    stock: Mapped[int] = mapped_column(Integer)
    reorder_level: Mapped[int] = mapped_column(Integer)


class QueueEntry(Base):
    """Prescription waiting for the pharmacist. Dose instructions are read from the EMR service."""
    __tablename__ = "prescription_queue"
    prescription_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    encounter_id: Mapped[str] = mapped_column(String(40))
    patient_id: Mapped[str] = mapped_column(String(40), index=True)
    doctor_id: Mapped[str] = mapped_column(String(20))
    items: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(12), default="pending", index=True)
    received_at: Mapped[datetime] = mapped_column(TZ)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    decision_reason: Mapped[str | None] = mapped_column(String(300))
    verified_by: Mapped[str | None] = mapped_column(String(60))
    verified_at: Mapped[datetime | None] = mapped_column(TZ)


class Dispense(Base):
    __tablename__ = "dispenses"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    prescription_id: Mapped[str] = mapped_column(
        ForeignKey("prescription_queue.prescription_id"), unique=True)
    items: Mapped[list] = mapped_column(JSON)
    dispensed_by: Mapped[str] = mapped_column(String(60))
    dispensed_at: Mapped[datetime] = mapped_column(TZ)
