from datetime import date, datetime

from sqlalchemy import Boolean, Date, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from common.crypto import Encrypted
from common.db import TZ, Base


class Patient(Base):
    __tablename__ = "patients"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    date_of_birth: Mapped[date] = mapped_column(Date)
    gender: Mapped[str] = mapped_column(String(20))
    phone: Mapped[str] = mapped_column(String(20))
    email: Mapped[str | None] = mapped_column(String(120))
    address: Mapped[str | None] = mapped_column(String(250))
    insurance_id: Mapped[str | None] = mapped_column(Encrypted(400))
    consent: Mapped[bool] = mapped_column(Boolean)
    consent_at: Mapped[datetime] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ)


Index("uq_patient_identity", func.lower(Patient.name), Patient.date_of_birth, Patient.phone, unique=True)
