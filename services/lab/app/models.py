from datetime import datetime

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.db import TZ, Base


class LabTest(Base):
    __tablename__ = "lab_tests"
    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    group: Mapped[str] = mapped_column(String(40))
    unit: Mapped[str] = mapped_column(String(20))
    low: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    critical_low: Mapped[float | None] = mapped_column(Float)
    critical_high: Mapped[float | None] = mapped_column(Float)
    price: Mapped[int] = mapped_column(Integer)


class LabOrder(Base):
    __tablename__ = "orders"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    encounter_id: Mapped[str] = mapped_column(String(40))
    patient_id: Mapped[str] = mapped_column(String(40), index=True)
    doctor_id: Mapped[str] = mapped_column(String(20), index=True)
    tests: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(12), default="ordered", index=True)
    ordered_at: Mapped[datetime] = mapped_column(TZ)
    collected_at: Mapped[datetime | None] = mapped_column(TZ)
    completed_at: Mapped[datetime | None] = mapped_column(TZ)


class Result(Base):
    __tablename__ = "results"
    __table_args__ = (UniqueConstraint("order_id", "test"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    test: Mapped[str] = mapped_column(ForeignKey("lab_tests.code"))
    value: Mapped[float] = mapped_column(Float)
    flag: Mapped[str] = mapped_column(String(14))
    abnormal: Mapped[bool] = mapped_column(Boolean)
    entered_by: Mapped[str] = mapped_column(String(60))
    entered_at: Mapped[datetime] = mapped_column(TZ)


class CriticalAlert(Base):
    __tablename__ = "critical_alerts"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"))
    patient_id: Mapped[str] = mapped_column(String(40))
    doctor_id: Mapped[str] = mapped_column(String(20), index=True)
    test: Mapped[str] = mapped_column(String(20))
    value: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(14), default="sent", index=True)
    created_at: Mapped[datetime] = mapped_column(TZ)
    acknowledged_by: Mapped[str | None] = mapped_column(String(60))
    acknowledged_at: Mapped[datetime | None] = mapped_column(TZ)


class Explanation(Base):
    """Patient-friendly text. The patient sees results only after a doctor releases one."""
    __tablename__ = "explanations"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    content: Mapped[str] = mapped_column(Text)
    sources: Mapped[list] = mapped_column(JSON)
    ai_generated: Mapped[bool] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(String(10), default="draft")
    created_at: Mapped[datetime] = mapped_column(TZ)
    reviewed_by: Mapped[str | None] = mapped_column(String(60))
    reviewed_at: Mapped[datetime | None] = mapped_column(TZ)
