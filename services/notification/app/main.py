"""Notification service: templates, scheduled reminders and delivery through mock providers."""
import asyncio
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert

from common.auth import User, current_user, deny, require
from common.context import new_id, patient_ref, utcnow
from common.db import FailedWork, SessionLocal, get_db, paginate
from common.errors import invalid, not_found
from common.http import call
from common.logging import log
from common.service import create_app

from .models import Notification, ProviderMessage

HOSPITAL_TZ = ZoneInfo("Asia/Kolkata")
MAX_ATTEMPTS = 4
FAILING = set(filter(None, os.environ.get("MOCK_FAIL_RECIPIENTS", "").split(",")))
router = APIRouter(prefix="/v1", tags=["notifications"])

# Messages name no condition, medicine or value, because a phone screen is not private.
TEMPLATES = {
    "welcome": "Welcome to CityCare. Your patient number is {patient_id}.",
    "appointment_confirmed": "Your {department} appointment is confirmed for {when}.",
    "appointment_changed": "Your {department} appointment has moved to {when}.",
    "appointment_cancelled": "Your {department} appointment on {when} is cancelled.",
    "reminder_24h": "Reminder: {department} appointment tomorrow, {when}.",
    "reminder_2h": "Reminder: {department} appointment today, {when}.",
    "slot_offered": "A {department} slot is free on {when}. Open the portal to book it.",
    "result_ready": "Results for lab order {order_id} are ready for review.",
    "critical_value": "URGENT: critical result on lab order {order_id}. Acknowledge it in the portal now.",
    "stock_low": "Stock of {drug_id} is at {level}, below the reorder level.",
    "admitted": "You have been admitted to {ward}, bed {bed_id}.",
    "discharged": "You have been discharged. Your instructions and bill are in the portal.",
    "admission_cancelled": "Your admission has been cancelled.",
    "invoice_ready": "Invoice {invoice_id} for INR {amount} is ready in the portal.",
    "payment_received": "We received INR {amount} for invoice {invoice_id}. Thank you.",
    "triage_escalation": "URGENT: possible emergency, task {task_id}. Open your approvals now.",
    "approval_expired": "Nobody decided task {task_id} in time. Please follow up.",
    "explanation_released": "Your doctor has released new results. Read them in the portal.",
    "bill_explained": "An explanation of invoice {invoice_id} is ready in the portal.",
}


class NotificationIn(BaseModel):
    recipient_id: str = Field(max_length=40)
    template: str = Field(max_length=40)
    params: dict[str, str] = {}
    dedupe_key: str = Field(min_length=8, max_length=120)


# Sent before everything else: a critical lab value must not wait behind thousands of booking messages.
URGENT = ("critical_value", "triage_escalation")


def view(n: Notification) -> dict:
    return {"id": n.id, "recipient_id": n.recipient_id, "channel": n.channel, "template": n.template,
            "message": TEMPLATES[n.template].format(**n.params), "status": n.status, "due_at": n.due_at,
            "sent_at": n.sent_at, "attempts": n.attempts, "destination": n.destination,
            "urgent": n.template in URGENT}


def schedule(db, key: str, template: str, recipient_id: str, params: dict, kind: str = "patient",
             channel: str = "sms", due: datetime | None = None, subject: str | None = None) -> None:
    try:
        TEMPLATES[template].format(**params)
    except KeyError as exc:
        raise invalid("The template does not exist or a value is missing") from exc
    db.execute(insert(Notification).values(
        id=new_id("NT"), dedupe_key=f"{key}:{template}", recipient_type=kind, recipient_id=recipient_id,
        channel=channel, template=template, params=params, subject_ref=subject, due_at=due or utcnow(),
        status="pending", attempts=0, created_at=utcnow()).on_conflict_do_nothing())


@router.get("/notifications")
def list_notifications(status: str | None = None, page: int = Query(1, ge=1),
                       size: int = Query(20, ge=1, le=100), user: User = Depends(current_user),
                       db=Depends(get_db)):
    """Everyone sees their own messages; the administrator and SRE see delivery status for all."""
    query = select(Notification).order_by(Notification.created_at.desc())
    if user.role not in ("administrator", "sre", "service"):
        query = query.where(Notification.recipient_id == (user.patient_id or user.staff_id))
    if status:
        query = query.where(Notification.status == status)
    hide = ("message", "destination") if user.role == "sre" else ()

    def visible(n: Notification) -> dict:
        row = {k: v for k, v in view(n).items() if k not in hide}
        if user.role == "sre" and n.recipient_type == "patient":
            row["recipient_id"] = patient_ref(n.recipient_id)  # the SRE works without patient identifiers
        return row
    return paginate(db, query, page, size, visible)


@router.get("/notifications/{notification_id}")
def read_notification(notification_id: str, user: User = Depends(current_user), db=Depends(get_db)):
    notification = db.get(Notification, notification_id)
    if notification is None:
        raise not_found("Notification")
    if user.role not in ("administrator", "service") and notification.recipient_id != (
            user.patient_id or user.staff_id):
        deny(user, "notification", notification_id, "own_messages_only")
    return view(notification)


@router.post("/notifications", status_code=202)
def send(body: NotificationIn, _: User = Depends(require("notification", "W")), db=Depends(get_db)):
    kind = "patient" if body.recipient_id.startswith("P-") else "staff"
    schedule(db, body.dedupe_key, body.template, body.recipient_id, body.params, kind)
    db.commit()
    return {"status": "accepted"}


# ---- delivery -----------------------------------------------------------------------------------------

def destination(n: Notification) -> str:
    """Looks the contact up when sending, and keeps only a masked copy."""
    if n.recipient_type == "staff":
        return f"pager:{n.recipient_id}"
    contact = call("patient", "GET", f"/v1/patients/{n.recipient_id}")
    if n.channel == "email" and contact.get("email"):
        name, _, domain = contact["email"].partition("@")
        return f"{name[:1]}•••@{domain}"
    return f"•••••{contact['phone'][-3:]}"


def deliver_due() -> int:
    with SessionLocal() as db:
        due = db.scalars(select(Notification).where(
            Notification.status == "pending", Notification.due_at <= utcnow(),
        ).order_by(Notification.template.in_(URGENT).desc(), Notification.due_at).limit(20).with_for_update(skip_locked=True)).all()
        for n in due:
            n.attempts += 1
            try:
                n.destination = destination(n)
                if n.recipient_id in FAILING:
                    raise ConnectionError("mock provider refused the message")
                db.execute(insert(ProviderMessage).values(notification_id=n.id, accepted_at=utcnow())
                           .on_conflict_do_nothing())
                n.status, n.sent_at = "sent", utcnow()
                log("notification.sent", operation=n.template, status="sent")
            except Exception as exc:
                code = getattr(exc, "code", "NOTIFICATION_FAILED")
                if n.attempts >= MAX_ATTEMPTS:
                    n.status = "failed"
                    db.add(FailedWork(kind="notification", reference=n.id, error_code=code))
                else:
                    n.due_at = utcnow() + timedelta(seconds=5 * 2 ** n.attempts)
                log("notification.failed", "WARNING", operation=n.template, status=n.status, error_code=code)
        db.commit()
        return len(due)


async def deliver() -> None:
    """Several senders work side by side; each row is locked by the one that sends it."""
    await asyncio.gather(*(_sender() for _ in range(4)))


async def _sender() -> None:
    while True:
        try:
            count = await asyncio.to_thread(deliver_due)
        except Exception as exc:
            count = 0
            log("notification.worker_failed", "ERROR", exc_info=(type(exc), exc, exc.__traceback__))
        if not count:
            await asyncio.sleep(1)


# ---- events -------------------------------------------------------------------------------------------

def when(value: str) -> str:
    return datetime.fromisoformat(value).astimezone(HOSPITAL_TZ).strftime("%d %b %Y, %I:%M %p")


def appointment_params(data: dict) -> dict:
    return {"department": data["department"].replace("_", " "), "when": when(data["slot"])}


def cancel_reminders(db, appointment_id: str) -> None:
    db.execute(update(Notification).where(
        Notification.subject_ref == appointment_id, Notification.status == "pending",
        Notification.template.in_(("reminder_24h", "reminder_2h"))).values(status="cancelled"))


def add_reminders(db, data: dict, event_id: str) -> None:
    start = datetime.fromisoformat(data["slot"])
    for template, hours in (("reminder_24h", 24), ("reminder_2h", 2)):
        if start - timedelta(hours=hours) > utcnow():
            schedule(db, event_id, template, data["patient_id"], appointment_params(data),
                     due=start - timedelta(hours=hours), subject=data["appointment_id"])


def on_registered(db, data, e):
    schedule(db, e.event_id, "welcome", data["patient_id"], {"patient_id": data["patient_id"]}, channel="email")


def on_booked(db, data, e):
    schedule(db, e.event_id, "appointment_confirmed", data["patient_id"], appointment_params(data),
             subject=data["appointment_id"])
    add_reminders(db, data, e.event_id)


def on_rescheduled(db, data, e):
    cancel_reminders(db, data["appointment_id"])
    schedule(db, e.event_id, "appointment_changed", data["patient_id"], appointment_params(data),
             subject=data["appointment_id"])
    add_reminders(db, data, e.event_id)


def on_cancelled(db, data, e):
    cancel_reminders(db, data["appointment_id"])
    schedule(db, e.event_id, "appointment_cancelled", data["patient_id"], appointment_params(data),
             subject=data["appointment_id"])


def on_offered(db, data, e):
    schedule(db, e.event_id, "slot_offered", data["patient_id"], appointment_params(data))


def on_result(db, data, e):
    schedule(db, data["order_id"], "result_ready", data["doctor_id"], {"order_id": data["order_id"]}, "staff")


def on_critical(db, data, e):
    # Same key as the Lab Results Agent, so the doctor gets one message even when both send it.
    schedule(db, data["alert_id"], "critical_value", data["doctor_id"], {"order_id": data["order_id"]}, "staff",
             subject=data["alert_id"])


def on_stock_low(db, data, e):
    schedule(db, e.event_id, "stock_low", "ST-pharmacist",
             {"drug_id": data["drug_id"], "level": str(data["level"])}, "staff", "email")


def on_admitted(db, data, e):
    schedule(db, e.event_id, "admitted", data["patient_id"], {"ward": data["ward"], "bed_id": data["bed_id"]})


def on_discharged(db, data, e):
    schedule(db, e.event_id, "discharged", data["patient_id"], {})


def on_admission_cancelled(db, data, e):
    schedule(db, e.event_id, "admission_cancelled", data["patient_id"], {})


def money(data: dict) -> dict:
    return {"invoice_id": data["invoice_id"], "amount": f"{data['amount']:,.2f}"}


def on_invoice(db, data, e):
    schedule(db, e.event_id, "invoice_ready", data["patient_id"], money(data), channel="email")


def on_payment(db, data, e):
    schedule(db, e.event_id, "payment_received", data["patient_id"], money(data))


app = create_app("notification", [router], {
    "PatientRegistered": on_registered, "AppointmentBooked": on_booked,
    "AppointmentRescheduled": on_rescheduled, "AppointmentCancelled": on_cancelled,
    "WaitingListOffered": on_offered, "LabResultReady": on_result, "CriticalLabValueDetected": on_critical,
    "StockBelowReorderLevel": on_stock_low, "PatientAdmitted": on_admitted, "PatientDischarged": on_discharged,
    "AdmissionCancelled": on_admission_cancelled, "InvoiceGenerated": on_invoice,
    "PaymentReceived": on_payment}, [deliver])
