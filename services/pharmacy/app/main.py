"""Pharmacy and Inventory service: verification queue, dispensing and stock."""
from collections import Counter
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.audit import audit
from common.auth import User, require
from common.context import new_id, utcnow
from common.db import get_db, paginate
from common.errors import conflict, invalid, not_found
from common.events import publish
from common.service import create_app
from common.telemetry import pharmacy_stock_low

from .models import Dispense, Drug, QueueEntry

router = APIRouter(prefix="/v1", tags=["pharmacy"])


class VerifyIn(BaseModel):
    decision: Literal["approve", "override", "reject"]
    reason: str | None = Field(None, min_length=5, max_length=300)
    warnings: list[str] = Field(default=[], max_length=20)


class DispenseIn(BaseModel):
    prescription_id: str = Field(max_length=40)


class ReceiveIn(BaseModel):
    quantity: int = Field(ge=1, le=10000)


def row(record) -> dict:
    return {c.name: getattr(record, c.name) for c in record.__table__.columns}


def crosses_reorder_level(before: int, after: int, level: int) -> bool:
    """Alert once, when the stock passes the level, not on every later dispense."""
    return after <= level < before


@router.get("/pharmacy/queue")
def queue(status: str = "pending", page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
          user: User = Depends(require("pharmacy", "R")), db=Depends(get_db)):
    result = paginate(db, select(QueueEntry).where(QueueEntry.status == status)
                      .order_by(QueueEntry.received_at), page, size, row)
    audit(db, user, "read", "prescription_queue", status)
    db.commit()
    return result


@router.post("/pharmacy/queue/{prescription_id}/verify")
def verify(prescription_id: str, body: VerifyIn, user: User = Depends(require("pharmacy", "A")),
           db=Depends(get_db)):
    entry = db.get(QueueEntry, prescription_id, with_for_update=True)
    if entry is None:
        raise not_found("Prescription")
    if entry.status != "pending":
        raise conflict("This prescription has already been checked", "INVALID_STATE")
    if body.decision != "approve" and not body.reason:
        raise invalid("Give a reason")
    if body.decision == "approve" and body.warnings:
        raise invalid("Override with a reason, or reject, when there are warnings")
    entry.status = "rejected" if body.decision == "reject" else "verified"
    entry.warnings, entry.decision_reason = body.warnings, body.reason
    entry.verified_by, entry.verified_at = user.id, utcnow()
    audit(db, user, body.decision, "prescription", prescription_id, entry.patient_id, "medication_safety")
    db.commit()
    return row(entry)


@router.post("/dispense", status_code=201)
def dispense(body: DispenseIn, user: User = Depends(require("pharmacy", "W")), db=Depends(get_db)):
    entry = db.get(QueueEntry, body.prescription_id, with_for_update=True)
    if entry is None:
        raise not_found("Prescription")
    if entry.status != "verified":
        raise conflict("Only a verified prescription can be dispensed", "INVALID_STATE")
    needed = Counter()
    for item in entry.items:
        needed[item["drug_id"]] += item["quantity"]
    # Locked in a fixed order so that two dispenses cannot deadlock.
    drugs = {d.id: d for d in db.scalars(select(Drug).where(Drug.id.in_(needed)).order_by(Drug.id)
                                         .with_for_update())}
    if short := [drugs[i].name if i in drugs else i for i, q in needed.items()
                 if i not in drugs or drugs[i].stock < q]:
        raise conflict(f"Not enough stock: {', '.join(short)}", "OUT_OF_STOCK")

    low = []
    for drug_id, quantity in needed.items():
        drug, before = drugs[drug_id], drugs[drug_id].stock
        drug.stock -= quantity
        if crosses_reorder_level(before, drug.stock, drug.reorder_level):
            publish(db, "StockBelowReorderLevel", {"drug_id": drug_id, "level": drug.stock})
            low.append(drug.category)
    items = [{"drug_id": i, "quantity": q, "unit_price": drugs[i].unit_price} for i, q in needed.items()]
    record = Dispense(id=new_id("DI"), prescription_id=entry.prescription_id, items=items,
                      dispensed_by=user.id, dispensed_at=utcnow())
    db.add(record)
    entry.status = "dispensed"
    publish(db, "MedicationDispensed", {"patient_id": entry.patient_id, "encounter_id": entry.encounter_id,
                                        "prescription_id": entry.prescription_id, "items": items})
    audit(db, user, "dispense", "prescription", entry.prescription_id, entry.patient_id)
    db.commit()
    for category in low:
        pharmacy_stock_low.add(1, {"category": category})
    return row(record)


@router.get("/stock")
def stock(low_only: bool = False, page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=100),
          _: User = Depends(require("pharmacy", "R")), db=Depends(get_db)):
    query = select(Drug).order_by(Drug.name)
    if low_only:
        query = query.where(Drug.stock <= Drug.reorder_level)
    return paginate(db, query, page, size, lambda d: {**row(d), "low": d.stock <= d.reorder_level})


@router.post("/stock/{drug_id}/receive")
def receive(drug_id: str, body: ReceiveIn, user: User = Depends(require("pharmacy", "W")),
            db=Depends(get_db)):
    drug = db.get(Drug, drug_id, with_for_update=True)
    if drug is None:
        raise not_found("Medicine")
    drug.stock += body.quantity
    audit(db, user, "receive", "stock", drug_id, purpose="inventory")
    db.commit()
    return row(drug)


def on_prescription(db, data, envelope):
    db.add(QueueEntry(prescription_id=data["prescription_id"], encounter_id=data["encounter_id"],
                      patient_id=data["patient_id"], doctor_id=data["doctor_id"], items=data["items"],
                      status="pending", received_at=envelope.occurred_at, warnings=[]))


app = create_app("pharmacy", [router], {"PrescriptionIssued": on_prescription})
