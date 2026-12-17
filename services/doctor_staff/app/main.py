"""Doctor and Staff service: departments, doctors, weekly schedules and slots."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from common.audit import audit
from common.auth import User, current_user, require
from common.context import utcnow
from common.db import get_db, paginate
from common.errors import conflict, not_found
from common.service import create_app

from .models import Department, Doctor, Slot

HOSPITAL_TZ = ZoneInfo("Asia/Kolkata")
TIME = r"^([01]\d|2[0-3]):[0-5]\d$"
router = APIRouter(prefix="/v1", tags=["doctors and staff"])


class Availability(BaseModel):
    weekday: int = Field(ge=0, le=6)
    start: str = Field(pattern=TIME)
    end: str = Field(pattern=TIME)


class ScheduleUpdate(BaseModel):
    schedule: list[Availability] = Field(max_length=14)


class SlotGeneration(BaseModel):
    doctor_id: str
    from_date: date
    days: int = Field(7, ge=1, le=60)


class SlotStatus(BaseModel):
    status: str = Field(pattern="^(free|blocked)$")


def doctor_view(d: Doctor) -> dict:
    return {"id": d.id, "name": d.name, "department": d.department, "qualification": d.qualification,
            "schedule": d.schedule, "slot_minutes": d.slot_minutes}


def slot_view(s: Slot) -> dict:
    return {"id": s.id, "doctor_id": s.doctor_id, "department": s.department, "starts_at": s.starts_at,
            "status": s.status}


def generate_slots(db, doctor: Doctor, start: date, days: int) -> int:
    """Create missing slots from the weekly schedule. Safe to run again."""
    rows, step = [], timedelta(minutes=doctor.slot_minutes)
    for offset in range(days):
        day = start + timedelta(days=offset)
        for window in (w for w in doctor.schedule if w["weekday"] == day.weekday()):
            at = datetime.combine(day, time.fromisoformat(window["start"]), HOSPITAL_TZ)
            end = datetime.combine(day, time.fromisoformat(window["end"]), HOSPITAL_TZ)
            while at + step <= end:
                rows.append({"id": f"S-{doctor.id[2:]}-{at:%Y%m%d%H%M}", "doctor_id": doctor.id,
                             "department": doctor.department, "starts_at": at, "status": "free"})
                at += step
    if not rows:
        return 0
    return len(db.execute(insert(Slot).values(rows).on_conflict_do_nothing().returning(Slot.id)).all())


@router.get("/departments")
def departments(_: User = Depends(current_user), db=Depends(get_db)):
    rows = db.scalars(select(Department).order_by(Department.name)).all()
    return {"items": [{"code": d.code, "name": d.name, "block": d.block} for d in rows]}


@router.get("/doctors")
def doctors(department: str | None = None, page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=100),
            _: User = Depends(current_user), db=Depends(get_db)):
    query = select(Doctor).order_by(Doctor.name)
    if department:
        query = query.where(Doctor.department == department)
    return paginate(db, query, page, size, doctor_view)


@router.put("/doctors/{doctor_id}/schedule")
def set_schedule(doctor_id: str, body: ScheduleUpdate, user: User = Depends(require("staff", "W")),
                 db=Depends(get_db)):
    doctor = db.get(Doctor, doctor_id)
    if doctor is None:
        raise not_found("Doctor")
    doctor.schedule = [w.model_dump() for w in body.schedule]
    audit(db, user, "update", "schedule", doctor_id, purpose="administration")
    db.commit()
    return doctor_view(doctor)


@router.get("/doctors/{doctor_id}/slots")
def doctor_slots(doctor_id: str, on: date, _: User = Depends(current_user), db=Depends(get_db)):
    return {"items": [slot_view(s) for s in _slots(db, on, doctor_id=doctor_id)]}


@router.get("/slots")
def search_slots(on: date, department: str | None = None, status: str | None = None,
                 _: User = Depends(current_user), db=Depends(get_db)):
    return {"items": [slot_view(s) for s in _slots(db, on, department=department, status=status)]}


def _slots(db, on: date, department=None, doctor_id=None, status=None):
    start = datetime.combine(on, time.min, HOSPITAL_TZ)
    query = select(Slot).where(Slot.starts_at >= max(start, utcnow()),
                               Slot.starts_at < start + timedelta(days=1)).order_by(Slot.starts_at)
    if department:
        query = query.where(Slot.department == department)
    if doctor_id:
        query = query.where(Slot.doctor_id == doctor_id)
    if status:
        query = query.where(Slot.status == status)
    return db.scalars(query.limit(500)).all()


@router.get("/slots/{slot_id}")
def read_slot(slot_id: str, _: User = Depends(current_user), db=Depends(get_db)):
    slot = db.get(Slot, slot_id)
    if slot is None:
        raise not_found("Slot")
    return slot_view(slot)


@router.post("/slots", status_code=201)
def create_slots(body: SlotGeneration, user: User = Depends(require("staff", "W")), db=Depends(get_db)):
    doctor = db.get(Doctor, body.doctor_id)
    if doctor is None:
        raise not_found("Doctor")
    created = generate_slots(db, doctor, body.from_date, body.days)
    audit(db, user, "create", "slots", doctor.id, purpose="administration")
    db.commit()
    return {"created": created}


@router.put("/slots/{slot_id}")
def set_slot_status(slot_id: str, body: SlotStatus, user: User = Depends(require("staff", "W")),
                    db=Depends(get_db)):
    slot = db.get(Slot, slot_id, with_for_update=True)
    if slot is None:
        raise not_found("Slot")
    if slot.status == "booked":
        raise conflict("This slot has an appointment. Reschedule the appointment first")
    slot.status = body.status
    audit(db, user, "update", "slot", slot_id, purpose="administration")
    db.commit()
    return slot_view(slot)


def _mark(db, slot_id: str, status: str) -> None:
    slot = db.get(Slot, slot_id, with_for_update=True)
    if slot and slot.status != "blocked":
        slot.status = status


def on_booked(db, data, _):
    _mark(db, data["slot_id"], "booked")


def on_rescheduled(db, data, _):
    _mark(db, data["old_slot_id"], "free")
    _mark(db, data["slot_id"], "booked")


def on_cancelled(db, data, _):
    _mark(db, data["slot_id"], "free")


app = create_app("doctor-staff", [router], {
    "AppointmentBooked": on_booked, "AppointmentRescheduled": on_rescheduled,
    "AppointmentCancelled": on_cancelled})
