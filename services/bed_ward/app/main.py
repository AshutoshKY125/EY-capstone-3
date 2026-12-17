"""Bed and Ward service: beds, admission, transfer, discharge and occupancy."""
import asyncio
import math
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError

from common.audit import audit
from common.auth import User, require
from common.context import new_id, utcnow
from common.db import SessionLocal, get_db, paginate
from common.errors import conflict, not_found
from common.events import publish
from common.http import call
from common.logging import log
from common.service import create_app
from common.telemetry import beds_occupancy_ratio

from .models import Admission, Bed, Ward

router = APIRouter(prefix="/v1", tags=["beds and wards"])


class AdmitIn(BaseModel):
    patient_id: str = Field(max_length=40)
    ward: str = Field(max_length=40)
    bed_id: str | None = Field(None, max_length=40)


class TransferIn(BaseModel):
    bed_id: str = Field(max_length=40)


class BedIn(BaseModel):
    status: Literal["free", "maintenance"]


def row(record) -> dict:
    return {c.name: getattr(record, c.name) for c in record.__table__.columns}


def stay_days(admitted, ended) -> int:
    """Every started day is charged, with a minimum of one."""
    return max(1, math.ceil((ended - admitted).total_seconds() / 86400))


def occupancy(db) -> list[dict]:
    occupied = func.sum(case((Bed.status == "occupied", 1), else_=0))
    rows = db.execute(select(Ward.code, Ward.name, func.count(Bed.id), occupied)
                      .join(Bed, Bed.ward == Ward.code).group_by(Ward.code, Ward.name).order_by(Ward.name))
    return [{"ward": c, "name": n, "beds": total, "occupied": int(used), "ratio": round(int(used) / total, 3)}
            for c, n, total, used in rows]


def active_admission(db, admission_id: str) -> Admission:
    admission = db.get(Admission, admission_id, with_for_update=True)
    if admission is None:
        raise not_found("Admission")
    if admission.status != "active":
        raise conflict("This admission has ended", "INVALID_STATE")
    return admission


def claim_bed(db, ward: str | None, bed_id: str | None) -> Bed:
    if bed_id:
        bed = db.get(Bed, bed_id, with_for_update=True)
        if bed is None:
            raise not_found("Bed")
        if bed.status != "free" or (ward and bed.ward != ward):
            raise conflict("This bed is not available", "BED_TAKEN")
    else:
        bed = db.scalar(select(Bed).where(Bed.ward == ward, Bed.status == "free").order_by(Bed.id).limit(1)
                        .with_for_update(skip_locked=True))
        if bed is None:
            raise conflict("There is no free bed in this ward", "WARD_FULL")
    bed.status = "occupied"
    return bed


def event_data(db, admission: Admission) -> dict:
    return {"patient_id": admission.patient_id, "admission_id": admission.id, "bed_id": admission.bed_id,
            "ward": admission.ward, "daily_rate": db.get(Ward, admission.ward).daily_rate}


@router.get("/wards/occupancy")
def ward_occupancy(_: User = Depends(require("bed", "R")), db=Depends(get_db)):
    return {"items": occupancy(db)}


@router.get("/beds")
def list_beds(ward: str | None = None, status: str | None = None, _: User = Depends(require("bed", "R")),
              db=Depends(get_db)):
    query = select(Bed).order_by(Bed.id)
    if ward:
        query = query.where(Bed.ward == ward)
    if status:
        query = query.where(Bed.status == status)
    return {"items": [row(b) for b in db.scalars(query)]}


@router.put("/beds/{bed_id}")
def set_bed(bed_id: str, body: BedIn, user: User = Depends(require("bed", "W")), db=Depends(get_db)):
    bed = db.get(Bed, bed_id, with_for_update=True)
    if bed is None:
        raise not_found("Bed")
    if bed.status == "occupied":
        raise conflict("Discharge or transfer the patient first", "BED_TAKEN")
    bed.status = body.status
    audit(db, user, "update", "bed", bed_id, purpose="ward_management")
    db.commit()
    return row(bed)


@router.get("/admissions")
def list_admissions(status: str = "active", page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=100),
                    user: User = Depends(require("bed", "R")), db=Depends(get_db)):
    result = paginate(db, select(Admission).where(Admission.status == status)
                      .order_by(Admission.admitted_at.desc()), page, size, row)
    audit(db, user, "read", "admission_list", status)
    db.commit()
    return result


@router.post("/admissions", status_code=201)
def admit(body: AdmitIn, user: User = Depends(require("bed", "W")), db=Depends(get_db)):
    call("patient", "GET", f"/v1/patients/{body.patient_id}", user.token)  # 404 when unknown
    bed = claim_bed(db, body.ward, body.bed_id)
    admission = Admission(id=new_id("AD"), patient_id=body.patient_id, bed_id=bed.id, ward=bed.ward,
                          status="active", admitted_at=utcnow())
    db.add(admission)
    try:
        db.flush()
    except IntegrityError as exc:
        raise conflict("This patient is already admitted", "ALREADY_ADMITTED") from exc
    publish(db, "PatientAdmitted", event_data(db, admission))
    audit(db, user, "admit", "admission", admission.id, body.patient_id)
    db.commit()
    return row(admission)


@router.post("/admissions/{admission_id}/transfer")
def transfer(admission_id: str, body: TransferIn, user: User = Depends(require("bed", "W")),
             db=Depends(get_db)):
    """The stay is billed at the rate of the ward the patient is discharged from."""
    admission = active_admission(db, admission_id)
    new_bed = claim_bed(db, None, body.bed_id)
    db.get(Bed, admission.bed_id, with_for_update=True).status = "free"
    admission.bed_id, admission.ward = new_bed.id, new_bed.ward
    audit(db, user, "transfer", "admission", admission_id, admission.patient_id)
    db.commit()
    return row(admission)


@router.post("/admissions/{admission_id}/discharge")
def discharge(admission_id: str, user: User = Depends(require("bed", "W")), db=Depends(get_db)):
    admission = active_admission(db, admission_id)
    admission.status, admission.ended_at = "discharged", utcnow()
    db.get(Bed, admission.bed_id, with_for_update=True).status = "free"
    days = stay_days(admission.admitted_at, admission.ended_at)
    publish(db, "PatientDischarged", {**event_data(db, admission), "days": days})
    audit(db, user, "discharge", "admission", admission_id, admission.patient_id)
    db.commit()
    return {**row(admission), "days": days}


@router.post("/admissions/{admission_id}/cancel")
def cancel(admission_id: str, user: User = Depends(require("bed", "W")), db=Depends(get_db)):
    """Compensation for an admission made by mistake: frees the bed and voids the stay charge."""
    admission = active_admission(db, admission_id)
    admission.status, admission.ended_at = "cancelled", utcnow()
    db.get(Bed, admission.bed_id, with_for_update=True).status = "free"
    publish(db, "AdmissionCancelled", {"patient_id": admission.patient_id, "admission_id": admission_id,
                                       "bed_id": admission.bed_id})
    audit(db, user, "cancel", "admission", admission_id, admission.patient_id)
    db.commit()
    return row(admission)


def record_occupancy() -> None:
    with SessionLocal() as db:
        for ward in occupancy(db):
            beds_occupancy_ratio.set(ward["ratio"], {"ward": ward["ward"]})


async def publish_occupancy() -> None:
    while True:
        try:
            await asyncio.to_thread(record_occupancy)
        except Exception as exc:
            log("beds.occupancy_failed", "ERROR", exc_info=(type(exc), exc, exc.__traceback__))
        await asyncio.sleep(15)


app = create_app("bed-ward", [router], workers=[publish_occupancy])
