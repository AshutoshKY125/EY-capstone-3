from datetime import datetime

from sqlalchemy import Index, String, text
from sqlalchemy.orm import Mapped, mapped_column

from common.db import TZ, Base


class Appointment(Base):
    __tablename__ = "appointments"
    # The database, not the application, guarantees that a slot is booked only once.
    __table_args__ = (Index("uq_active_slot", "slot_id", unique=True,
                            postgresql_where=text("status IN ('booked', 'checked_in')")),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(40), index=True)
    doctor_id: Mapped[str] = mapped_column(String(20), index=True)
    department: Mapped[str] = mapped_column(String(40))
    slot_id: Mapped[str] = mapped_column(String(40))
    slot_start: Mapped[datetime] = mapped_column(TZ, index=True)
    status: Mapped[str] = mapped_column(String(12), default="booked")
    channel: Mapped[str] = mapped_column(String(12))
    created_at: Mapped[datetime] = mapped_column(TZ)
    checked_in_at: Mapped[datetime | None] = mapped_column(TZ)


class WaitingEntry(Base):
    __tablename__ = "waiting_list"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(40), index=True)
    department: Mapped[str] = mapped_column(String(40), index=True)
    status: Mapped[str] = mapped_column(String(10), default="waiting")
    offered_slot_id: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(TZ)
