from datetime import datetime

from sqlalchemy import JSON, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from common.db import TZ, Base


class Department(Base):
    __tablename__ = "departments"
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    block: Mapped[str] = mapped_column(String(20))


class Doctor(Base):
    __tablename__ = "doctors"
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    department: Mapped[str] = mapped_column(ForeignKey("departments.code"), index=True)
    qualification: Mapped[str] = mapped_column(String(80))
    # Weekly availability: [{"weekday": 0, "start": "09:00", "end": "13:00"}], Monday is 0.
    schedule: Mapped[list] = mapped_column(JSON)
    slot_minutes: Mapped[int] = mapped_column(Integer, default=30)


class Slot(Base):
    __tablename__ = "slots"
    __table_args__ = (UniqueConstraint("doctor_id", "starts_at"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    doctor_id: Mapped[str] = mapped_column(ForeignKey("doctors.id"))
    department: Mapped[str] = mapped_column(String(40), index=True)
    starts_at: Mapped[datetime] = mapped_column(TZ, index=True)
    status: Mapped[str] = mapped_column(String(10), default="free")
