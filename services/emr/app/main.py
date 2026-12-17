"""Clinical Records (EMR) service: encounters, vitals, notes, orders, prescriptions and summaries."""
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from common.audit import audit
from common.auth import User, deny, require, require_role
from common.context import new_id, utcnow
from common.db import get_db, paginate
from common.errors import conflict, invalid, not_found
from common.events import publish
from common.http import call
from common.service import create_app
from common.telemetry import opd_wait_ms, prescriptions_issued

from .models import (
    AdmissionReference,
    Allergy,
    Document,
    Encounter,
    Note,
    OrderRecord,
    Prescription,
    ResultReference,
    TriageNote,
    Vitals,
)

router = APIRouter(prefix="/v1", tags=["clinical records"])


class WalkIn(BaseModel):
    patient_id: str = Field(max_length=40)
    department: str = Field(max_length=40)


class VitalsIn(BaseModel):
    temperature_c: float = Field(ge=30, le=45)
    pulse: int = Field(ge=20, le=250)
    systolic: int = Field(ge=50, le=280)
    diastolic: int = Field(ge=20, le=180)
    respiratory_rate: int = Field(ge=4, le=70)
    spo2: int = Field(ge=40, le=100)


class NoteIn(BaseModel):
    complaints: str = Field(min_length=2, max_length=4000)
    diagnosis: str = Field(min_length=2, max_length=2000)
    plan: str = Field(min_length=2, max_length=4000)
    amendment_reason: str | None = Field(None, max_length=200)


class OrderIn(BaseModel):
    tests: list[str] = Field(min_length=1, max_length=10)


class RxLine(BaseModel):
    drug_id: str = Field(max_length=20)
    dose: str = Field(min_length=1, max_length=60)
    frequency: str = Field(min_length=1, max_length=60)
    days: int = Field(ge=1, le=90)
    quantity: int = Field(ge=1, le=300)


class PrescriptionIn(BaseModel):
    encounter_id: str = Field(max_length=40)
    items: list[RxLine] = Field(min_length=1, max_length=15)


class AllergyIn(BaseModel):
    patient_id: str = Field(max_length=40)
    substance: str = Field(min_length=2, max_length=60)
    severity: Literal["mild", "moderate", "severe"]


class TriageIn(BaseModel):
    urgency: Literal["routine", "soon", "urgent", "immediate"]
    department: str = Field(max_length=40)
    reasons: list[str] = Field(max_length=12)
    suggested_urgency: Literal["routine", "soon", "urgent", "immediate"] | None = None


class DocumentIn(BaseModel):
    encounter_id: str = Field(max_length=40)
    kind: Literal["encounter_summary", "discharge_summary"]
    content: str = Field(min_length=10, max_length=12000)
    sources: list[str] = Field(default=[], max_length=50)
    ai_generated: bool = False


class ReviewIn(BaseModel):
    decision: Literal["approve", "reject"]
    content: str | None = Field(None, min_length=10, max_length=12000)


def row(record, *hide: str) -> dict:
    return {c.name: getattr(record, c.name) for c in record.__table__.columns if c.name not in hide}


def clinical_staff(user: User, resource_id: str) -> None:
    """Patients see approved summaries only and pharmacists see prescriptions and allergies only."""
    if set(user.perms("emr")) & {"O", "M"}:
        deny(user, "emr", resource_id, "clinical_staff_only")


def find(db, encounter_id: str, lock: bool = False) -> Encounter:
    encounter = db.get(Encounter, encounter_id, with_for_update=lock)
    if encounter is None:
        raise not_found("Encounter")
    return encounter


def active(db, encounter_id: str) -> Encounter:
    encounter = find(db, encounter_id, lock=True)
    if encounter.status != "in_progress":
        raise conflict("Start the consultation first" if encounter.status == "waiting"
                       else "This encounter is closed", "INVALID_STATE")
    return encounter


# ---- encounters -------------------------------------------------------------------------------------

@router.post("/encounters", status_code=201)
def open_encounter(body: WalkIn, user: User = Depends(require("emr", "W")), db=Depends(get_db)):
    """For visits without an appointment, such as ward reviews. Others open on check-in."""
    encounter = Encounter(id=new_id("E"), patient_id=body.patient_id, doctor_id=user.staff_id,
                          department=body.department, status="waiting", checked_in_at=utcnow())
    db.add(encounter)
    audit(db, user, "create", "encounter", encounter.id, body.patient_id)
    db.commit()
    return row(encounter)


@router.get("/encounters")
def list_encounters(patient_id: str | None = None, status: str | None = None, mine: bool = False,
                    page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                    user: User = Depends(require("emr", "R")), db=Depends(get_db)):
    clinical_staff(user, patient_id or "list")
    query = select(Encounter).order_by(Encounter.checked_in_at.desc())
    if patient_id:
        query = query.where(Encounter.patient_id == patient_id)
    if status:
        query = query.where(Encounter.status == status)
    if mine and user.staff_id:
        query = query.where(Encounter.doctor_id == user.staff_id)
    result = paginate(db, query, page, size, row)
    audit(db, user, "read", "encounter_list", patient_id or "all", patient_id)
    db.commit()
    return result


@router.get("/encounters/waiting-times")
def waiting_times(_: User = Depends(require_role("administrator", "service")), db=Depends(get_db)):
    """Counts and averages for the last 24 hours. Contains no patient data."""
    now = utcnow()
    groups: dict[str, dict] = {}
    for e in db.scalars(select(Encounter).where(Encounter.checked_in_at > now - timedelta(hours=24))):
        g = groups.setdefault(e.department, {"waiting_now": 0, "minutes": []})
        g["waiting_now"] += e.status == "waiting"
        g["minutes"].append(((e.started_at or now) - e.checked_in_at).total_seconds() / 60)
    return {"items": [{"department": d, "waiting_now": g["waiting_now"], "visits": len(g["minutes"]),
                       "average_wait_minutes": round(sum(g["minutes"]) / len(g["minutes"]))}
                      for d, g in sorted(groups.items())]}


@router.post("/encounters/{encounter_id}/triage", status_code=201)
def record_triage(encounter_id: str, body: TriageIn, user: User = Depends(require("emr", "V")), db=Depends(get_db)):
    """Saves the nurse's decision. The agent's suggestion alone is never stored as triage."""
    encounter = find(db, encounter_id)
    note = TriageNote(id=new_id("TR"), encounter_id=encounter_id, **body.model_dump(), recorded_by=user.id,
                      recorded_at=utcnow())
    db.add(note)
    audit(db, user, "create", "triage", note.id, encounter.patient_id)
    db.commit()
    return row(note)


@router.get("/encounters/{encounter_id}")
def read_encounter(encounter_id: str, user: User = Depends(require("emr", "R")), db=Depends(get_db)):
    clinical_staff(user, encounter_id)
    e = find(db, encounter_id)

    def rows(model, order, column=None):
        return [row(r) for r in db.scalars(select(model).where(
            (column if column is not None else model.encounter_id) == (
                e.patient_id if column is not None else e.id)).order_by(order))]

    orders = rows(OrderRecord, OrderRecord.created_at)
    references = db.scalars(select(ResultReference).where(
        ResultReference.order_id.in_([o["id"] for o in orders]))).all()
    for order in orders:
        order["results"] = [row(r) for r in references if r.order_id == order["id"]]
    audit(db, user, "read", "encounter", e.id, e.patient_id)
    db.commit()
    return {**row(e), "allergies": rows(Allergy, Allergy.substance, Allergy.patient_id),
            "triage": rows(TriageNote, TriageNote.recorded_at),
            "vitals": rows(Vitals, Vitals.recorded_at), "notes": rows(Note, Note.version.desc()),
            "orders": orders, "prescriptions": rows(Prescription, Prescription.created_at),
            "documents": rows(Document, Document.created_at),
            "admissions": rows(AdmissionReference, AdmissionReference.admitted_at,
                               AdmissionReference.patient_id)}


@router.post("/encounters/{encounter_id}/start")
def start(encounter_id: str, user: User = Depends(require("emr", "W")), db=Depends(get_db)):
    encounter = find(db, encounter_id, lock=True)
    if encounter.status != "waiting":
        raise conflict("This consultation has already started", "INVALID_STATE")
    encounter.status, encounter.started_at = "in_progress", utcnow()
    audit(db, user, "start", "encounter", encounter_id, encounter.patient_id)
    db.commit()
    opd_wait_ms.record((encounter.started_at - encounter.checked_in_at).total_seconds() * 1000,
                       {"department": encounter.department})
    return row(encounter)


@router.post("/encounters/{encounter_id}/vitals", status_code=201)
def record_vitals(encounter_id: str, body: VitalsIn, user: User = Depends(require("emr", "V")),
                  db=Depends(get_db)):
    encounter = find(db, encounter_id)
    if encounter.status == "closed":
        raise conflict("This encounter is closed", "INVALID_STATE")
    vitals = Vitals(id=new_id("V"), encounter_id=encounter_id, **body.model_dump(), recorded_by=user.id,
                    recorded_at=utcnow())
    db.add(vitals)
    audit(db, user, "create", "vitals", vitals.id, encounter.patient_id)
    db.commit()
    return row(vitals)


@router.post("/encounters/{encounter_id}/notes", status_code=201)
def save_note(encounter_id: str, body: NoteIn, user: User = Depends(require("emr", "W")), db=Depends(get_db)):
    encounter = find(db, encounter_id, lock=True)
    if encounter.status == "waiting":
        raise conflict("Start the consultation first", "INVALID_STATE")
    version = (db.scalar(select(func.max(Note.version)).where(Note.encounter_id == encounter_id)) or 0) + 1
    if version > 1 and not body.amendment_reason:
        raise invalid("Give a reason for the amendment")
    note = Note(id=new_id("N"), encounter_id=encounter_id, version=version, **body.model_dump(),
                author=user.id, created_at=utcnow())
    db.add(note)
    audit(db, user, "create" if version == 1 else "amend", "note", note.id, encounter.patient_id)
    db.commit()
    return row(note)


@router.post("/encounters/{encounter_id}/orders", status_code=201)
def order_tests(encounter_id: str, body: OrderIn, user: User = Depends(require("emr", "X")),
                db=Depends(get_db)):
    known = {t["code"] for t in call("lab", "GET", "/v1/lab/tests", user.token)["items"]}
    if unknown := set(body.tests) - known:
        raise invalid(f"Unknown test: {', '.join(sorted(unknown))}")
    encounter = active(db, encounter_id)
    order = OrderRecord(id=new_id("L"), encounter_id=encounter_id, patient_id=encounter.patient_id,
                        doctor_id=encounter.doctor_id, tests=sorted(set(body.tests)), created_at=utcnow())
    db.add(order)
    publish(db, "LabOrdered", {"patient_id": order.patient_id, "order_id": order.id,
                               "encounter_id": encounter_id, "doctor_id": order.doctor_id,
                               "tests": order.tests})
    audit(db, user, "create", "lab_order", order.id, order.patient_id)
    db.commit()
    return row(order)


@router.post("/encounters/{encounter_id}/close")
def close(encounter_id: str, user: User = Depends(require("emr", "W")), db=Depends(get_db)):
    encounter = active(db, encounter_id)
    if not db.scalar(select(Note.id).where(Note.encounter_id == encounter_id).limit(1)):
        raise conflict("Record the consultation notes before closing", "INVALID_STATE")
    encounter.status, encounter.closed_at = "closed", utcnow()
    publish(db, "EncounterClosed", {"patient_id": encounter.patient_id, "encounter_id": encounter_id,
                                    "doctor_id": encounter.doctor_id, "department": encounter.department,
                                    "services": ["consultation"]})
    audit(db, user, "close", "encounter", encounter_id, encounter.patient_id)
    db.commit()
    return row(encounter)


# ---- prescriptions and allergies ----------------------------------------------------------------------

@router.post("/prescriptions", status_code=201)
def prescribe(body: PrescriptionIn, user: User = Depends(require("emr", "X")), db=Depends(get_db)):
    known = {d["id"] for d in call("pharmacy", "GET", "/v1/stock", user.token, params={"size": 100})["items"]}
    if unknown := {i.drug_id for i in body.items} - known:
        raise invalid(f"Unknown medicine: {', '.join(sorted(unknown))}")
    encounter = active(db, body.encounter_id)
    prescription = Prescription(
        id=new_id("RX"), encounter_id=encounter.id, patient_id=encounter.patient_id,
        doctor_id=encounter.doctor_id, items=[i.model_dump() for i in body.items], status="issued",
        created_at=utcnow())
    db.add(prescription)
    # Dose instructions stay in this service; the event carries drug codes and quantities only.
    publish(db, "PrescriptionIssued", {
        "patient_id": encounter.patient_id, "prescription_id": prescription.id, "encounter_id": encounter.id,
        "doctor_id": encounter.doctor_id,
        "items": [{"drug_id": i.drug_id, "quantity": i.quantity} for i in body.items]})
    audit(db, user, "create", "prescription", prescription.id, encounter.patient_id)
    db.commit()
    prescriptions_issued.add(1)
    return row(prescription)


@router.get("/prescriptions/{prescription_id}")
def read_prescription(prescription_id: str, user: User = Depends(require("emr", "R")), db=Depends(get_db)):
    prescription = db.get(Prescription, prescription_id)
    if prescription is None:
        raise not_found("Prescription")
    user.check_patient(prescription.patient_id, "emr")
    audit(db, user, "read", "prescription", prescription_id, prescription.patient_id)
    db.commit()
    return row(prescription)


@router.get("/allergies")
def list_allergies(patient_id: str, user: User = Depends(require("emr", "R")), db=Depends(get_db)):
    user.check_patient(patient_id, "emr")
    items = [row(a) for a in db.scalars(select(Allergy).where(Allergy.patient_id == patient_id))]
    audit(db, user, "read", "allergies", patient_id, patient_id)
    db.commit()
    return {"items": items}


@router.post("/allergies", status_code=201)
def add_allergy(body: AllergyIn, user: User = Depends(require("emr", "V")), db=Depends(get_db)):
    allergy = Allergy(id=new_id("AL"), patient_id=body.patient_id, substance=body.substance.strip().lower(),
                      severity=body.severity)
    db.add(allergy)
    audit(db, user, "create", "allergy", allergy.id, body.patient_id)
    db.commit()
    return row(allergy)


# ---- summaries ----------------------------------------------------------------------------------------

@router.post("/documents", status_code=201)
def save_draft(body: DocumentIn, user: User = Depends(require("emr", "D")), db=Depends(get_db)):
    encounter = find(db, body.encounter_id)
    document = Document(id=new_id("DOC"), patient_id=encounter.patient_id, **body.model_dump(),
                        status="draft", created_by=user.id, created_at=utcnow())
    db.add(document)
    audit(db, user, "create", "document", document.id, encounter.patient_id)
    db.commit()
    return row(document)


@router.get("/documents")
def list_documents(patient_id: str, user: User = Depends(require("emr", "R")), db=Depends(get_db)):
    user.check_patient(patient_id, "emr")
    if "M" in user.perms("emr"):
        deny(user, "document", patient_id, "clinical_staff_only")
    query = select(Document).where(Document.patient_id == patient_id).order_by(Document.created_at.desc())
    if "O" in user.perms("emr"):
        query = query.where(Document.status == "approved")
    items = [row(d) for d in db.scalars(query)]
    audit(db, user, "read", "documents", patient_id, patient_id)
    db.commit()
    return {"items": items}


@router.post("/documents/{document_id}/review")
def review(document_id: str, body: ReviewIn, user: User = Depends(require("emr", "A")), db=Depends(get_db)):
    """A doctor may edit the text while approving it."""
    document = db.get(Document, document_id, with_for_update=True)
    if document is None:
        raise not_found("Document")
    if document.status != "draft":
        raise conflict("This document has already been reviewed", "INVALID_STATE")
    if body.content:
        document.content = body.content
    document.status = "approved" if body.decision == "approve" else "rejected"
    document.reviewed_by, document.reviewed_at = user.id, utcnow()
    audit(db, user, body.decision, "document", document_id, document.patient_id, "clinical_sign_off")
    db.commit()
    return row(document)


# ---- events -------------------------------------------------------------------------------------------

def on_registered(db, data, _):
    """Nothing to prepare; the record is created by the first encounter."""


def on_checked_in(db, data, envelope):
    db.add(Encounter(id=new_id("E"), appointment_id=data["appointment_id"], patient_id=data["patient_id"],
                     doctor_id=data["doctor_id"], department=data["department"], status="waiting",
                     checked_in_at=envelope.occurred_at))


def on_result(db, data, _):
    db.add(ResultReference(result_ref=data["result_ref"], order_id=data["order_id"], test=data["test"],
                           abnormal=data["abnormal"], received_at=utcnow()))


def on_dispensed(db, data, _):
    prescription = db.get(Prescription, data["prescription_id"])
    if prescription:
        prescription.status = "dispensed"


def on_admitted(db, data, envelope):
    db.add(AdmissionReference(admission_id=data["admission_id"], patient_id=data["patient_id"],
                              ward=data["ward"], admitted_at=envelope.occurred_at))


def on_discharged(db, data, envelope):
    admission = db.get(AdmissionReference, data["admission_id"])
    if admission is None:
        raise RuntimeError("admission event not processed yet")  # retried
    admission.discharged_at = envelope.occurred_at


app = create_app("emr", [router], {
    "PatientRegistered": on_registered, "PatientCheckedIn": on_checked_in, "LabResultReady": on_result,
    "MedicationDispensed": on_dispensed, "PatientAdmitted": on_admitted, "PatientDischarged": on_discharged})
