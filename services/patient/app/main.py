"""Patient service: registration, demographics, consent and search."""
from datetime import date

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from common.audit import audit
from common.auth import User, deny, require
from common.context import new_id, utcnow
from common.db import get_db, paginate
from common.errors import conflict, invalid, not_found
from common.events import publish
from common.service import create_app

from .models import Patient

router = APIRouter(prefix="/v1/patients", tags=["patients"])
PHONE = r"^\+?[0-9]{10,14}$"


class NewPatient(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    date_of_birth: date
    gender: str = Field(pattern="^(female|male|other|undisclosed)$")
    phone: str = Field(pattern=PHONE)
    email: EmailStr | None = None
    address: str | None = Field(None, max_length=250)
    insurance_id: str | None = Field(None, max_length=40)
    consent: bool


class ContactUpdate(BaseModel):
    phone: str | None = Field(None, pattern=PHONE)
    email: EmailStr | None = None
    address: str | None = Field(None, max_length=250)
    insurance_id: str | None = Field(None, max_length=40)


def view(p: Patient, user: User) -> dict:
    today, born = date.today(), p.date_of_birth
    age = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    minimal = {"id": p.id, "name": p.name, "age": age, "gender": p.gender}
    if "M" in user.perms("patient"):
        return minimal
    insurance = p.insurance_id
    if insurance and user.role != "patient":
        insurance = "•••• " + insurance[-4:]
    return {**minimal, "date_of_birth": born, "phone": p.phone, "email": p.email, "address": p.address,
            "insurance_id": insurance, "consent": p.consent, "consent_at": p.consent_at}


def find(db, patient_id: str) -> Patient:
    patient = db.get(Patient, patient_id)
    if patient is None:
        raise not_found("Patient")
    return patient


@router.post("", status_code=201)
def register(body: NewPatient, user: User = Depends(require("patient", "W")), db=Depends(get_db)):
    if user.role == "patient":
        deny(user, "patient", "new", "registration_is_staff_only")
    if not body.consent:
        raise invalid("Consent is required to register a patient")
    if body.date_of_birth > date.today():
        raise invalid("Date of birth cannot be in the future")
    patient = Patient(id=new_id("P"), **body.model_dump(), consent_at=utcnow(), created_at=utcnow())
    db.add(patient)
    try:
        db.flush()
    except IntegrityError as exc:
        raise conflict("A patient with this name, date of birth and phone is already registered",
                       "DUPLICATE_PATIENT") from exc
    publish(db, "PatientRegistered", {"patient_id": patient.id})
    audit(db, user, "create", "patient", patient.id, patient.id, "registration")
    db.commit()
    return view(patient, user)


@router.get("")
def search(q: str = Query("", max_length=60), ids: str = Query("", max_length=2000),
           page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
           user: User = Depends(require("patient", "R")), db=Depends(get_db)):
    """Search by name, phone or id. `ids` looks up a known comma-separated set."""
    query = select(Patient).order_by(Patient.name)
    if "O" in user.perms("patient"):
        query = query.where(Patient.id == user.patient_id)
    if ids:
        query = query.where(Patient.id.in_(ids.split(",")[:100]))
    if q:
        query = query.where(or_(Patient.name.icontains(q, autoescape=True), Patient.id == q.upper(),
                                Patient.phone.contains(q, autoescape=True)))
    result = paginate(db, query, page, size, lambda p: view(p, user))
    for item in result["items"]:
        audit(db, user, "read", "patient", item["id"], item["id"], "search")
    db.commit()
    return result


@router.get("/{patient_id}")
def read(patient_id: str, user: User = Depends(require("patient", "R")), db=Depends(get_db)):
    user.check_patient(patient_id, "patient")
    patient = find(db, patient_id)
    audit(db, user, "read", "patient", patient_id, patient_id)
    db.commit()
    return view(patient, user)


@router.put("/{patient_id}")
def update(patient_id: str, body: ContactUpdate, user: User = Depends(require("patient", "W")),
           db=Depends(get_db)):
    user.check_patient(patient_id, "patient")
    patient = find(db, patient_id)
    for key, value in body.model_dump(exclude_unset=True).items():
        if key == "phone" and value is None:
            raise invalid("Phone number is required")
        setattr(patient, key, value)
    audit(db, user, "update", "patient", patient_id, patient_id, "contact_details")
    db.commit()
    return view(patient, user)


app = create_app("patient", [router])
