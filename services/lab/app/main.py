"""Lab service: orders, samples, results, reference ranges and critical-value alerts."""
import asyncio
import os
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.audit import audit
from common.auth import User, current_user, require
from common.context import new_id, patient_ref, utcnow
from common.db import SessionLocal, get_db, paginate
from common.errors import conflict, invalid, not_found
from common.events import publish
from common.logging import log
from common.service import create_app
from common.telemetry import lab_critical_alerts, lab_turnaround_ms, start_at_zero

from .models import CriticalAlert, Explanation, LabOrder, LabTest, Result

ACK_MINUTES = float(os.environ.get("CRITICAL_ACK_MINUTES", "10"))
router = APIRouter(prefix="/v1/lab", tags=["lab"])


class ResultIn(BaseModel):
    test: str = Field(max_length=20)
    value: float = Field(ge=0, le=100000, allow_inf_nan=False)


class ResultsIn(BaseModel):
    results: list[ResultIn] = Field(min_length=1, max_length=10)


class ExplanationIn(BaseModel):
    content: str = Field(min_length=10, max_length=6000)
    sources: list[str] = Field(default=[], max_length=30)
    ai_generated: bool = False


class ReviewIn(BaseModel):
    decision: Literal["approve", "reject"]
    content: str | None = Field(None, min_length=10, max_length=6000)


def row(record) -> dict:
    return {c.name: getattr(record, c.name) for c in record.__table__.columns}


def flag_value(test, value: float) -> str:
    """Critical limits are checked before the reference range. Limits themselves count as critical."""
    if test.critical_low is not None and value <= test.critical_low:
        return "critical_low"
    if test.critical_high is not None and value >= test.critical_high:
        return "critical_high"
    if value < test.low:
        return "low"
    return "high" if value > test.high else "normal"


def find(db, order_id: str, lock: bool = False) -> LabOrder:
    order = db.get(LabOrder, order_id, with_for_update=lock)
    if order is None:
        raise not_found("Lab order")
    return order


def detail(db, order: LabOrder) -> dict:
    tests = {t.code: t for t in db.scalars(select(LabTest).where(LabTest.code.in_(order.tests)))}
    results = [{**row(r), "name": tests[r.test].name, "unit": tests[r.test].unit, "low": tests[r.test].low,
                "high": tests[r.test].high}
               for r in db.scalars(select(Result).where(Result.order_id == order.id).order_by(Result.test))]
    explanations = [row(e) for e in db.scalars(select(Explanation).where(Explanation.order_id == order.id)
                                               .order_by(Explanation.created_at.desc()))]
    return {**row(order), "results": results, "explanations": explanations}


@router.get("/tests")
def list_tests(_: User = Depends(current_user), db=Depends(get_db)):
    return {"items": [row(t) for t in db.scalars(select(LabTest).order_by(LabTest.name))]}


@router.get("/orders")
def list_orders(status: str | None = None, patient_id: str | None = None, page: int = Query(1, ge=1),
                size: int = Query(20, ge=1, le=100), user: User = Depends(require("lab", "R")),
                db=Depends(get_db)):
    query = select(LabOrder).order_by(LabOrder.ordered_at.desc())
    own = "O" in user.perms("lab")
    if own:
        patient_id = user.patient_id
        query = query.where(LabOrder.id.in_(select(Explanation.order_id).where(
            Explanation.status == "released")))
    if patient_id:
        query = query.where(LabOrder.patient_id == patient_id)
    if status:
        query = query.where(LabOrder.status == status)
    result = paginate(db, query, page, size, lambda o: for_patient(detail(db, o)) if own else row(o))
    audit(db, user, "read", "lab_order_list", patient_id or "all", patient_id)
    db.commit()
    return result


def for_patient(order: dict) -> dict:
    order["explanations"] = [e for e in order["explanations"] if e["status"] == "released"]
    return order


@router.get("/orders/{order_id}")
def read_order(order_id: str, user: User = Depends(require("lab", "R")), db=Depends(get_db)):
    order = find(db, order_id)
    user.check_patient(order.patient_id, "lab")
    body = detail(db, order)
    if "O" in user.perms("lab"):
        body = for_patient(body)
        if not body["explanations"]:
            raise conflict("Your doctor has not released these results yet", "NOT_RELEASED")
    audit(db, user, "read", "lab_order", order_id, order.patient_id)
    db.commit()
    return body


@router.post("/orders/{order_id}/collect")
def collect(order_id: str, user: User = Depends(require("lab", "W")), db=Depends(get_db)):
    order = find(db, order_id, lock=True)
    if order.status != "ordered":
        raise conflict("The sample has already been collected", "INVALID_STATE")
    order.status, order.collected_at = "collected", utcnow()
    audit(db, user, "collect", "lab_order", order_id, order.patient_id)
    db.commit()
    return row(order)


@router.post("/orders/{order_id}/results", status_code=201)
def enter_results(order_id: str, body: ResultsIn, user: User = Depends(require("lab", "W")),
                  db=Depends(get_db)):
    order = find(db, order_id, lock=True)
    if order.status != "collected":
        raise conflict("Collect the sample first" if order.status == "ordered"
                       else "Results for this order are complete", "INVALID_STATE")
    done = set(db.scalars(select(Result.test).where(Result.order_id == order_id)))
    codes = [r.test for r in body.results]
    if len(set(codes)) != len(codes) or set(codes) - set(order.tests) or set(codes) & done:
        raise invalid("Each ordered test takes one result")

    critical, groups = 0, []
    for item in body.results:
        test = db.get(LabTest, item.test)
        flag = flag_value(test, item.value)
        result = Result(id=new_id("R"), order_id=order_id, test=item.test, value=item.value, flag=flag,
                        abnormal=flag != "normal", entered_by=user.id, entered_at=utcnow())
        db.add(result)
        groups.append(test.group)
        publish(db, "LabResultReady", {
            "patient_id": order.patient_id, "order_id": order_id, "encounter_id": order.encounter_id,
            "doctor_id": order.doctor_id, "result_ref": result.id, "test": item.test,
            "abnormal": result.abnormal, "price": test.price})
        if flag.startswith("critical"):
            alert = CriticalAlert(id=new_id("CA"), order_id=order_id, patient_id=order.patient_id,
                                  doctor_id=order.doctor_id, test=item.test, value=item.value, status="sent",
                                  created_at=utcnow())
            db.add(alert)
            publish(db, "CriticalLabValueDetected", {
                "patient_id": order.patient_id, "alert_id": alert.id, "order_id": order_id,
                "doctor_id": order.doctor_id, "test": item.test, "value": item.value})
            critical += 1
    if done | set(codes) == set(order.tests):
        order.status, order.completed_at = "completed", utcnow()
    audit(db, user, "create", "lab_result", order_id, order.patient_id)
    db.commit()

    elapsed = (utcnow() - order.ordered_at).total_seconds() * 1000
    for group in groups:
        lab_turnaround_ms.record(elapsed, {"test_group": group})
    if critical:
        lab_critical_alerts.add(critical, {"status": "sent"})
        log("lab.critical_value", "WARNING", patient_ref=patient_ref(order.patient_id))
    return detail(db, order)


@router.get("/critical-alerts")
def list_alerts(status: str | None = None, page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
                user: User = Depends(require("lab", "A")), db=Depends(get_db)):
    query = select(CriticalAlert).where(CriticalAlert.doctor_id == user.staff_id).order_by(
        CriticalAlert.created_at.desc())
    if status:
        query = query.where(CriticalAlert.status == status)
    result = paginate(db, query, page, size, row)
    audit(db, user, "read", "critical_alerts", user.staff_id or "")
    db.commit()
    return result


@router.post("/critical-alerts/{alert_id}/acknowledge")
def acknowledge(alert_id: str, user: User = Depends(require("lab", "A")), db=Depends(get_db)):
    alert = db.get(CriticalAlert, alert_id, with_for_update=True)
    if alert is None:
        raise not_found("Alert")
    if alert.acknowledged_at:
        raise conflict("This alert has already been acknowledged", "INVALID_STATE")
    alert.status, alert.acknowledged_by, alert.acknowledged_at = "acknowledged", user.id, utcnow()
    audit(db, user, "acknowledge", "critical_alert", alert_id, alert.patient_id)
    db.commit()
    lab_critical_alerts.add(1, {"status": "acknowledged"})
    return {**row(alert), "seconds_to_acknowledge":
            round((alert.acknowledged_at - alert.created_at).total_seconds())}


@router.post("/orders/{order_id}/explanation", status_code=201)
def draft_explanation(order_id: str, body: ExplanationIn, user: User = Depends(require("lab", "D")),
                      db=Depends(get_db)):
    order = find(db, order_id)
    if order.status != "completed":
        raise conflict("Results are not complete yet", "INVALID_STATE")
    explanation = Explanation(id=new_id("X"), order_id=order_id, **body.model_dump(), status="draft",
                              created_at=utcnow())
    db.add(explanation)
    audit(db, user, "create", "explanation", explanation.id, order.patient_id)
    db.commit()
    return row(explanation)


@router.post("/explanations/{explanation_id}/review")
def review_explanation(explanation_id: str, body: ReviewIn, user: User = Depends(require("lab", "A")),
                       db=Depends(get_db)):
    explanation = db.get(Explanation, explanation_id, with_for_update=True)
    if explanation is None:
        raise not_found("Explanation")
    if explanation.status != "draft":
        raise conflict("This explanation has already been reviewed", "INVALID_STATE")
    if body.content:
        explanation.content = body.content
    explanation.status = "released" if body.decision == "approve" else "rejected"
    explanation.reviewed_by, explanation.reviewed_at = user.id, utcnow()
    order = find(db, explanation.order_id)
    audit(db, user, body.decision, "explanation", explanation_id, order.patient_id, "clinical_sign_off")
    db.commit()
    return row(explanation)


def on_ordered(db, data, envelope):
    db.add(LabOrder(id=data["order_id"], encounter_id=data["encounter_id"], patient_id=data["patient_id"],
                    doctor_id=data["doctor_id"], tests=data["tests"], status="ordered",
                    ordered_at=envelope.occurred_at))


def mark_late() -> int:
    with SessionLocal() as db:
        late = db.scalars(select(CriticalAlert).where(
            CriticalAlert.status == "sent",
            CriticalAlert.created_at < utcnow() - timedelta(minutes=ACK_MINUTES),
        ).with_for_update(skip_locked=True)).all()
        for alert in late:
            alert.status = "late"
            log("lab.critical_alert_late", "ERROR", patient_ref=patient_ref(alert.patient_id))
        db.commit()
    if late:
        lab_critical_alerts.add(len(late), {"status": "late"})
    return len(late)


async def watch_acknowledgements() -> None:
    while True:
        try:
            await asyncio.to_thread(mark_late)
        except Exception as exc:
            log("lab.watch_failed", "ERROR", exc_info=(type(exc), exc, exc.__traceback__))
        await asyncio.sleep(15)


app = create_app("lab", [router], {"LabOrdered": on_ordered}, [watch_acknowledgements])
start_at_zero(lab_critical_alerts, *({"status": s} for s in ("sent", "acknowledged", "late")))
