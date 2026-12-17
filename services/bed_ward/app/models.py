from datetime import datetime

from sqlalchemy import Float, ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column

from common.db import TZ, Base


class Ward(Base):
    __tablename__ = "wards"
    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    daily_rate: Mapped[float] = mapped_column(Float)


class Bed(Base):
    __tablename__ = "beds"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    ward: Mapped[str] = mapped_column(ForeignKey("wards.code"), index=True)
    status: Mapped[str] = mapped_column(String(12), default="free")


class Admission(Base):
    __tablename__ = "admissions"
    # One active patient per bed and one active bed per patient, guaranteed by the database.
    __table_args__ = (
        Index("uq_active_bed", "bed_id", unique=True, postgresql_where=text("status = 'active'")),
        Index("uq_active_patient", "patient_id", unique=True, postgresql_where=text("status = 'active'")),
    )
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    patient_id: Mapped[str] = mapped_column(String(40))
    bed_id: Mapped[str] = mapped_column(ForeignKey("beds.id"))
    ward: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(12), default="active", index=True)
    admitted_at: Mapped[datetime] = mapped_column(TZ)
    ended_at: Mapped[datetime | None] = mapped_column(TZ)
