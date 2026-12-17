"""Appointment service: booking, rescheduling, cancellation, check-in and waiting list."""
from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from common.audit import audit
from common.auth import User, deny, require, require_role
from common.context import new_id, patient_ref, utcnow
from common.db import get_db, paginate
from common.errors import AppError, conflict, invalid, not_found
from common.events import publish
from common.http import call
from common.logging import log
from common.service import create_app
from common.telemetry import appointments_booked, appointments_noshow

from .models import Appointment, WaitingEntry

HOSPITAL_TZ = ZoneInfo("Asia/Kolkata")
ACTIVE = ("booked", "checked_in")
router = APIRouter(prefix="/v1", tags=["appointments"])


class BookRequest(BaseModel):
    patient_id: str = Field(max_length=40)
    slot_id: str = Field(pattern=r"^S-[0-9-]{4,36}$")
    channel: Literal["agent", "portal", "reception"] = "portal"


class ChangeRequest(BaseModel):
    action: Literal["reschedule", "cancel", "no_show"]
    slot_id: str | None = Field(None, pattern=r"^S-[0-9-]{4,36}$")


class WaitingRequest(BaseModel):
    patient_id: str = Field(max_length=40)
    department: str = Field(max_length=40)


def view(a: Appointment) -> dict:
    return {"id": a.id, "patient_id": a.patient_id, "doctor_id": a.doctor_id, "department": a.department,
            "slot_id": a.slot_id, "starts_at": a.slot_start, "status": a.status, "channel": a.channel,
            "checked_in_at": a.checked_in_at}


def waiting_view(w: WaitingEntry) -> dict:
    return {"id": w.id, "patient_id": w.patient_id, "department": w.department, "status": w.status,
            "offered_slot_id": w.offered_slot_id, "created_at": w.created_at}


def bookable_slot(slot_id: str, user: User) -> dict:
    slot = call("doctor_staff", "GET", f"/v1/slots/{slot_id}", user.token)
    slot["starts_at"] = datetime.fromisoformat(slot["starts_at"])
    if slot["status"] == "blocked":
        raise conflict("This slot is not available", "SLOT_TAKEN")
    if slot["starts_at"] <= utcnow():
        raise invalid("This slot is in the past")
    return slot


def ensure_patient_exists(patient_id: str, user: User) -> None:
    """Catches typing errors at the desk. An outage of the Patient service does not stop booking."""
    try:
        call("patient", "GET", f"/v1/patients/{patient_id}", user.token)
    except AppError as exc:
        if exc.status < 500:
            raise


def load(db, appointment_id: str, user: User) -> Appointment:
    appointment = db.get(Appointment, appointment_id, with_for_update=True)
    if appointment is None:
        raise not_found("Appointment")
    user.check_patient(appointment.patient_id, "appointment")
    return appointment


def event_data(a: Appointment) -> dict:
    return {"patient_id": a.patient_id, "appointment_id": a.id, "doctor_id": a.doctor_id,
            "slot_id": a.slot_id, "slot": a.slot_start, "department": a.department, "channel": a.channel}


@router.get("/appointments/slots")
def free_slots(on: date, department: str, user: User = Depends(require("appointment", "R")),
               db=Depends(get_db)):
    slots = call("doctor_staff", "GET", "/v1/slots", user.token, params={
        "on": on.isoformat(), "department": department})["items"]
    taken = set(db.scalars(select(Appointment.slot_id).where(
        Appointment.slot_id.in_([s["id"] for s in slots]), Appointment.status.in_(ACTIVE))))
    return {"items": [{k: v for k, v in s.items() if k != "status"} for s in slots
                      if s["id"] not in taken and s["status"] != "blocked"]}


@router.post("/appointments", status_code=201)
def book(body: BookRequest, user: User = Depends(require("appointment", "W")), db=Depends(get_db)):
    user.check_patient(body.patient_id, "appointment")
    if user.role != "patient":
        ensure_patient_exists(body.patient_id, user)
    slot = bookable_slot(body.slot_id, user)
    appointment = Appointment(
        id=new_id("A"), patient_id=body.patient_id, doctor_id=slot["doctor_id"],
        department=slot["department"], slot_id=slot["id"], slot_start=slot["starts_at"], status="booked",
        channel="reception" if user.role == "receptionist" else body.channel, created_at=utcnow())
    db.add(appointment)
    try:
        db.flush()
    except IntegrityError as exc:
        raise conflict("This slot has just been taken. Choose another one", "SLOT_TAKEN") from exc
    for entry in db.scalars(select(WaitingEntry).where(
            WaitingEntry.patient_id == body.patient_id, WaitingEntry.department == slot["department"],
            WaitingEntry.status.in_(("waiting", "offered")))):
        entry.status = "booked"
    publish(db, "AppointmentBooked", event_data(appointment))
    audit(db, user, "create", "appointment", appointment.id, body.patient_id, "booking")
    db.commit()
    appointments_booked.add(1, {"channel": appointment.channel, "department": appointment.department})
    log("appointment.booked", patient_ref=patient_ref(body.patient_id), user_role=user.role, status=201)
    return view(appointment)


@router.get("/appointments")
def list_appointments(on: date | None = None, patient_id: str | None = None, status: str | None = None,
                      page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                      user: User = Depends(require("appointment", "R")), db=Depends(get_db)):
    query = select(Appointment).order_by(Appointment.slot_start)
    if "O" in user.perms("appointment"):
        patient_id = user.patient_id
    if patient_id:
        query = query.where(Appointment.patient_id == patient_id)
    if user.role == "doctor":
        query = query.where(Appointment.doctor_id == user.staff_id)
    if status:
        query = query.where(Appointment.status == status)
    if on:
        start = datetime.combine(on, time.min, HOSPITAL_TZ)
        query = query.where(Appointment.slot_start >= start, Appointment.slot_start < start + timedelta(days=1))
    return paginate(db, query, page, size, view)


@router.get("/appointments/statistics")
def statistics(_: User = Depends(require_role("administrator", "service")), db=Depends(get_db)):
    """Bookings today and tomorrow, and the no-show rate of the last 30 days. Contains no patient data."""
    start = datetime.combine(datetime.now(HOSPITAL_TZ).date(), time.min, HOSPITAL_TZ)
    groups: dict[str, dict] = {}
    for a in db.scalars(select(Appointment).where(Appointment.slot_start > start - timedelta(days=30),
                                                  Appointment.slot_start < start + timedelta(days=2))):
        g = groups.setdefault(a.department, {"today": 0, "tomorrow": 0, "past": 0, "missed": 0})
        active = a.status != "cancelled"
        g["today"] += active and start <= a.slot_start < start + timedelta(days=1)
        g["tomorrow"] += active and a.slot_start >= start + timedelta(days=1)
        g["past"] += a.status in ("checked_in", "no_show")
        g["missed"] += a.status == "no_show"
    return {"items": [{"department": d, "booked_today": g["today"], "booked_tomorrow": g["tomorrow"],
                       "no_show_rate": round(g["missed"] / g["past"], 2) if g["past"] else 0.0}
                      for d, g in sorted(groups.items())]}


@router.get("/appointments/{appointment_id}")
def read(appointment_id: str, user: User = Depends(require("appointment", "R")), db=Depends(get_db)):
    return view(load(db, appointment_id, user))


@router.put("/appointments/{appointment_id}")
def change(appointment_id: str, body: ChangeRequest, user: User = Depends(require("appointment", "W")),
           db=Depends(get_db)):
    if body.action == "no_show" and user.role == "patient":
        deny(user, "appointment", appointment_id, "staff_only")
    if body.action == "reschedule" and not body.slot_id:
        raise invalid("Choose the new slot")
    slot = bookable_slot(body.slot_id, user) if body.action == "reschedule" else None
    appointment = load(db, appointment_id, user)
    if appointment.status != "booked":
        raise conflict(f"An appointment that is {appointment.status.replace('_', ' ')} cannot be changed",
                       "INVALID_STATE")

    if body.action == "reschedule":
        old = appointment.slot_id
        if slot["id"] == old:
            raise invalid("The appointment is already in this slot")
        appointment.slot_id, appointment.slot_start = slot["id"], slot["starts_at"]
        appointment.doctor_id, appointment.department = slot["doctor_id"], slot["department"]
        try:
            db.flush()
        except IntegrityError as exc:
            raise conflict("This slot has just been taken. Choose another one", "SLOT_TAKEN") from exc
        publish(db, "AppointmentRescheduled", {**event_data(appointment), "old_slot_id": old})
    elif body.action == "cancel":
        appointment.status = "cancelled"
        publish(db, "AppointmentCancelled", event_data(appointment))
        offer_to_waiting_list(db, appointment)
    else:
        if appointment.slot_start > utcnow():
            raise invalid("The appointment time has not passed yet")
        appointment.status = "no_show"
    audit(db, user, body.action, "appointment", appointment_id, appointment.patient_id, "booking")
    db.commit()
    if body.action == "no_show":
        appointments_noshow.add(1, {"department": appointment.department})
    return view(appointment)


def offer_to_waiting_list(db, freed: Appointment) -> None:
    if freed.slot_start <= utcnow():
        return
    entry = db.scalar(select(WaitingEntry).where(
        WaitingEntry.department == freed.department, WaitingEntry.status == "waiting",
        WaitingEntry.patient_id != freed.patient_id,
    ).order_by(WaitingEntry.created_at).limit(1).with_for_update(skip_locked=True))
    if entry:
        entry.status, entry.offered_slot_id = "offered", freed.slot_id
        publish(db, "WaitingListOffered", {"patient_id": entry.patient_id, "waiting_id": entry.id,
                                           "slot_id": freed.slot_id, "slot": freed.slot_start,
                                           "department": freed.department})


@router.post("/appointments/{appointment_id}/checkin")
def check_in(appointment_id: str, user: User = Depends(require("appointment", "W")), db=Depends(get_db)):
    if user.role == "patient":
        deny(user, "appointment", appointment_id, "staff_only")
    appointment = load(db, appointment_id, user)
    if appointment.status != "booked":
        raise conflict("Only a booked appointment can be checked in", "INVALID_STATE")
    appointment.status, appointment.checked_in_at = "checked_in", utcnow()
    publish(db, "PatientCheckedIn", {
        "patient_id": appointment.patient_id, "appointment_id": appointment.id,
        "doctor_id": appointment.doctor_id, "department": appointment.department,
        "time": appointment.checked_in_at})
    audit(db, user, "check_in", "appointment", appointment_id, appointment.patient_id, "reception")
    db.commit()
    return view(appointment)


@router.post("/waiting-list", status_code=201)
def join_waiting_list(body: WaitingRequest, user: User = Depends(require("appointment", "W")),
                      db=Depends(get_db)):
    user.check_patient(body.patient_id, "appointment")
    entry = WaitingEntry(id=new_id("W"), patient_id=body.patient_id, department=body.department,
                         status="waiting", created_at=utcnow())
    db.add(entry)
    audit(db, user, "create", "waiting_list", entry.id, body.patient_id, "booking")
    db.commit()
    return waiting_view(entry)


@router.get("/waiting-list")
def waiting_list(page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                 user: User = Depends(require("appointment", "R")), db=Depends(get_db)):
    query = select(WaitingEntry).where(WaitingEntry.status.in_(("waiting", "offered"))).order_by(
        WaitingEntry.created_at)
    if "O" in user.perms("appointment"):
        query = query.where(WaitingEntry.patient_id == user.patient_id)
    return paginate(db, query, page, size, waiting_view)


app = create_app("appointment", [router])
