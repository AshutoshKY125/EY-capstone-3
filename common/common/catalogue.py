"""Event catalogue (guide 4.2): topics, subscribers and the data contract of every event.

Contracts carry identifiers and codes only. Names, contact details and clinical text are not allowed.
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Data(BaseModel):
    # Unknown fields are accepted so that producers can add fields without breaking consumers.
    model_config = ConfigDict(extra="allow")
    patient_id: str


class PatientRegistered(Data):
    pass


class AppointmentBooked(Data):
    appointment_id: str
    doctor_id: str
    slot_id: str
    slot: datetime
    department: str
    channel: str


class AppointmentRescheduled(AppointmentBooked):
    old_slot_id: str


class AppointmentCancelled(Data):
    appointment_id: str
    doctor_id: str
    slot_id: str
    slot: datetime
    department: str


class WaitingListOffered(Data):
    waiting_id: str
    slot_id: str
    slot: datetime
    department: str


class PatientCheckedIn(Data):
    appointment_id: str
    doctor_id: str
    department: str
    time: datetime


class LabOrdered(Data):
    order_id: str
    encounter_id: str
    doctor_id: str
    tests: list[str] = Field(min_length=1)


class LabResultReady(Data):
    order_id: str
    encounter_id: str
    doctor_id: str
    result_ref: str
    test: str
    abnormal: bool


class CriticalLabValueDetected(Data):
    alert_id: str
    order_id: str
    doctor_id: str
    test: str
    value: float


class RxItem(BaseModel):
    drug_id: str
    quantity: int = Field(gt=0)


class PricedItem(RxItem):
    unit_price: float


class PrescriptionIssued(Data):
    prescription_id: str
    encounter_id: str
    doctor_id: str
    items: list[RxItem] = Field(min_length=1)


class MedicationDispensed(Data):
    prescription_id: str
    encounter_id: str
    items: list[PricedItem]


class StockBelowReorderLevel(BaseModel):
    model_config = ConfigDict(extra="allow")
    drug_id: str
    level: int


class EncounterClosed(Data):
    encounter_id: str
    doctor_id: str
    department: str
    services: list[str]


class PatientAdmitted(Data):
    admission_id: str
    bed_id: str
    ward: str
    daily_rate: float


class PatientDischarged(PatientAdmitted):
    days: int


class AdmissionCancelled(Data):
    admission_id: str
    bed_id: str


class InvoiceGenerated(Data):
    invoice_id: str
    amount: float
    type: Literal["opd", "ipd"]


class PaymentReceived(Data):
    invoice_id: str
    amount: float


# event type -> (topic, contract, subscribing services)
CATALOGUE: dict[str, tuple[str, type[BaseModel], tuple[str, ...]]] = {
    "PatientRegistered": ("patient-events", PatientRegistered, ("billing", "emr", "notification")),
    "AppointmentBooked": ("appointment-events", AppointmentBooked, ("notification", "doctor-staff")),
    "AppointmentRescheduled": ("appointment-events", AppointmentRescheduled,
                               ("notification", "doctor-staff")),
    "AppointmentCancelled": ("appointment-events", AppointmentCancelled,
                             ("notification", "doctor-staff")),
    "WaitingListOffered": ("appointment-events", WaitingListOffered, ("notification",)),
    "PatientCheckedIn": ("appointment-events", PatientCheckedIn, ("emr",)),
    "LabOrdered": ("emr-events", LabOrdered, ("lab",)),
    "PrescriptionIssued": ("emr-events", PrescriptionIssued, ("pharmacy", "agents")),
    "EncounterClosed": ("emr-events", EncounterClosed, ("billing",)),
    "LabResultReady": ("lab-events", LabResultReady, ("emr", "notification", "billing", "agents")),
    "CriticalLabValueDetected": ("lab-events", CriticalLabValueDetected, ("notification", "agents")),
    "MedicationDispensed": ("pharmacy-events", MedicationDispensed, ("billing", "emr")),
    "StockBelowReorderLevel": ("pharmacy-events", StockBelowReorderLevel, ("notification",)),
    "PatientAdmitted": ("bed-events", PatientAdmitted, ("billing", "emr", "notification")),
    "PatientDischarged": ("bed-events", PatientDischarged, ("billing", "emr", "notification")),
    "AdmissionCancelled": ("bed-events", AdmissionCancelled, ("billing", "notification")),
    "InvoiceGenerated": ("billing-events", InvoiceGenerated, ("notification", "agents")),
    "PaymentReceived": ("billing-events", PaymentReceived, ("notification",)),
}


def subscribers(topic: str) -> list[str]:
    return sorted({s for t, _, subs in CATALOGUE.values() if t == topic for s in subs})


TOPICS = sorted({t for t, _, _ in CATALOGUE.values()})


class Envelope(BaseModel):
    event_id: str = Field(min_length=8, max_length=40)
    event_type: str
    event_version: Literal[1]
    occurred_at: datetime
    producer: str
    correlation_id: str
    traceparent: str = ""
    patient_ref: str | None = None
    data: dict

    def validated(self) -> "Envelope":
        if self.event_type not in CATALOGUE:
            raise ValueError("unknown event type")
        CATALOGUE[self.event_type][1].model_validate(self.data)
        return self
