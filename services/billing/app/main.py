"""Billing and Insurance service: charges from events, invoices, payments and claims."""
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from common.audit import audit
from common.auth import User, require
from common.context import new_id, utcnow
from common.db import get_db, paginate
from common.errors import conflict, invalid, not_found
from common.events import publish
from common.logging import log
from common.service import create_app
from common.telemetry import invoices_generated

from . import documents
from .models import Charge, Claim, Invoice, Payment

CONSULTATION_FEE = Decimal("600.00")
router = APIRouter(prefix="/v1", tags=["billing"])


class InvoiceIn(BaseModel):
    patient_id: str = Field(max_length=40)


class PaymentIn(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    method: Literal["cash", "card", "upi", "insurance"]


class ClaimIn(BaseModel):
    invoice_id: str = Field(max_length=40)
    documents: list[str] = Field(default=[], max_length=20)
    diagnosis_code: str | None = Field(None, max_length=10)


def row(record) -> dict:
    return {c.name: float(v) if isinstance(v := getattr(record, c.name), Decimal) else v
            for c in record.__table__.columns}


def required_documents(invoice_type: str, categories: set[str]) -> dict[str, str]:
    """Claim rules: document -> why the insurer needs it."""
    needed = {"id_proof": "Identity of the insured person",
              "insurance_card": "Policy number and validity"}
    if invoice_type == "ipd":
        needed["discharge_summary"] = "Required for every inpatient claim"
        needed["admission_note"] = "Required for every inpatient claim"
    if "lab" in categories:
        needed["lab_reports"] = "The invoice contains lab tests"
    if "pharmacy" in categories:
        needed["prescription"] = "The invoice contains medicines"
    return needed


def check_claim(invoice, charges, provided: list[str], code: str | None) -> list[dict]:
    import re

    needed = required_documents(invoice.type, {c.category for c in charges})
    findings = [{"type": "missing_document", "item": d, "reason": why} for d, why in needed.items()
                if d not in provided]
    if not code:
        findings.append({"type": "coding", "item": "diagnosis_code", "reason": "A diagnosis code is required"})
    elif not re.fullmatch(r"[A-TV-Z][0-9][0-9AB](\.[0-9A-Z]{1,4})?", code):
        findings.append({"type": "coding", "item": "diagnosis_code", "reason": "Not a valid ICD-10 format"})
    if sum((c.amount for c in charges), Decimal(0)) != invoice.total:
        findings.append({"type": "amount", "item": "total", "reason": "Invoice total does not match its items"})
    return findings


def invoice_charges(db, invoice_id: str) -> list[Charge]:
    return list(db.scalars(select(Charge).where(Charge.invoice_id == invoice_id).order_by(
        Charge.category, Charge.created_at)))


def find(db, invoice_id: str, user: User, lock: bool = False) -> Invoice:
    invoice = db.get(Invoice, invoice_id, with_for_update=lock)
    if invoice is None:
        raise not_found("Invoice")
    user.check_patient(invoice.patient_id, "billing")
    return invoice


def create_invoice(db, patient_id: str, kind: str) -> Invoice | None:
    charges = db.scalars(select(Charge).where(Charge.patient_id == patient_id, Charge.status == "open")
                         .order_by(Charge.category, Charge.created_at).with_for_update()).all()
    if not charges:
        return None
    invoice = Invoice(id=new_id("INV"), patient_id=patient_id, type=kind, paid=Decimal(0), status="issued",
                      total=sum((c.amount for c in charges), Decimal(0)), created_at=utcnow())
    db.add(invoice)
    db.flush()
    for charge in charges:
        charge.status, charge.invoice_id = "invoiced", invoice.id
    name = f"{invoice.id}.pdf"
    try:
        documents.save(name, documents.render(invoice, charges))
        invoice.document = name
    except Exception as exc:  # the invoice stays valid; the PDF is rebuilt when it is opened
        log("invoice.document_failed", "ERROR", error_code="DEP_UNAVAILABLE",
            exc_info=(type(exc), exc, exc.__traceback__))
    publish(db, "InvoiceGenerated", {"patient_id": patient_id, "invoice_id": invoice.id,
                                     "amount": float(invoice.total), "type": kind})
    return invoice


# ---- API ----------------------------------------------------------------------------------------------

@router.get("/charges")
def open_charges(patient_id: str, user: User = Depends(require("billing", "R")), db=Depends(get_db)):
    user.check_patient(patient_id, "billing")
    rows = db.scalars(select(Charge).where(Charge.patient_id == patient_id,
                                           Charge.status.in_(("open", "accruing"))))
    return {"items": [row(c) for c in rows]}


@router.post("/invoices", status_code=201)
def generate(body: InvoiceIn, user: User = Depends(require("billing", "W")), db=Depends(get_db)):
    if db.scalar(select(Charge.id).where(Charge.patient_id == body.patient_id, Charge.status == "accruing")):
        raise conflict("The patient is admitted. The invoice is created at discharge", "INVALID_STATE")
    invoice = create_invoice(db, body.patient_id, "opd")
    if invoice is None:
        raise conflict("There are no open charges for this patient", "NOTHING_TO_BILL")
    audit(db, user, "create", "invoice", invoice.id, body.patient_id, "billing")
    db.commit()
    invoices_generated.add(1, {"type": "opd"})
    return {**row(invoice), "items": [row(c) for c in invoice_charges(db, invoice.id)]}


@router.get("/invoices")
def list_invoices(patient_id: str | None = None, status: str | None = None, page: int = Query(1, ge=1),
                  size: int = Query(20, ge=1, le=100), user: User = Depends(require("billing", "R")),
                  db=Depends(get_db)):
    query = select(Invoice).order_by(Invoice.created_at.desc())
    if "O" in user.perms("billing"):
        patient_id = user.patient_id
    if patient_id:
        query = query.where(Invoice.patient_id == patient_id)
    if status:
        query = query.where(Invoice.status == status)
    return paginate(db, query, page, size, row)


@router.get("/invoices/{invoice_id}")
def read_invoice(invoice_id: str, user: User = Depends(require("billing", "R")), db=Depends(get_db)):
    invoice = find(db, invoice_id, user)
    audit(db, user, "read", "invoice", invoice_id, invoice.patient_id, "billing")
    db.commit()
    payments = db.scalars(select(Payment).where(Payment.invoice_id == invoice_id))
    claim = db.scalar(select(Claim).where(Claim.invoice_id == invoice_id))
    return {**row(invoice), "items": [row(c) for c in invoice_charges(db, invoice_id)],
            "payments": [row(p) for p in payments], "claim": row(claim) if claim else None}


@router.get("/invoices/{invoice_id}/pdf")
def invoice_pdf(invoice_id: str, user: User = Depends(require("billing", "R")), db=Depends(get_db)):
    invoice = find(db, invoice_id, user)
    content = documents.read(invoice.document) if invoice.document else None
    if content is None:
        content = documents.render(invoice, invoice_charges(db, invoice_id))
    audit(db, user, "read", "invoice_pdf", invoice_id, invoice.patient_id, "billing")
    db.commit()
    return Response(content, media_type="application/pdf",
                    headers={"content-disposition": f'inline; filename="{invoice_id}.pdf"'})


@router.post("/invoices/{invoice_id}/payments", status_code=201)
def pay(invoice_id: str, body: PaymentIn, user: User = Depends(require("billing", "W")), db=Depends(get_db)):
    """Records a payment received at the counter. No payment gateway is involved."""
    invoice = find(db, invoice_id, user, lock=True)
    if body.amount > invoice.total - invoice.paid:
        raise invalid(f"The amount is more than the balance of {invoice.total - invoice.paid:.2f}")
    db.add(Payment(id=new_id("PAY"), invoice_id=invoice_id, amount=body.amount, method=body.method,
                   received_by=user.id, received_at=utcnow()))
    invoice.paid += body.amount
    invoice.status = "paid" if invoice.paid == invoice.total else "part_paid"
    publish(db, "PaymentReceived", {"patient_id": invoice.patient_id, "invoice_id": invoice_id,
                                    "amount": float(body.amount)})
    audit(db, user, "payment", "invoice", invoice_id, invoice.patient_id, "billing")
    db.commit()
    return row(invoice)


@router.post("/claims/precheck")
def precheck(body: ClaimIn, user: User = Depends(require("billing", "R")), db=Depends(get_db)):
    invoice = find(db, body.invoice_id, user)
    findings = check_claim(invoice, invoice_charges(db, invoice.id), body.documents, body.diagnosis_code)
    return {"invoice_id": invoice.id, "ready": not findings, "findings": findings}


@router.post("/claims", status_code=201)
def submit_claim(body: ClaimIn, user: User = Depends(require("billing", "A")), db=Depends(get_db)):
    invoice = find(db, body.invoice_id, user, lock=True)
    findings = check_claim(invoice, invoice_charges(db, invoice.id), body.documents, body.diagnosis_code)
    if findings:
        raise conflict("Resolve the pre-check findings first", "CLAIM_INCOMPLETE")
    claim = Claim(id=new_id("CL"), invoice_id=invoice.id, patient_id=invoice.patient_id,
                  documents=body.documents, diagnosis_code=body.diagnosis_code, submitted_by=user.id,
                  submitted_at=utcnow(), **mock_insurer(invoice))
    db.add(claim)
    audit(db, user, "submit", "claim", claim.id, invoice.patient_id, "billing")
    db.commit()
    return row(claim)


def mock_insurer(invoice: Invoice) -> dict:
    """Stands in for a real insurer: accepts small claims and puts large ones under review."""
    return {"status": "accepted" if invoice.total <= 50000 else "in_review",
            "insurer_reference": f"MOCK-{invoice.id[4:]}"}


# ---- events -------------------------------------------------------------------------------------------

def add_charge(db, source_ref: str, patient_id: str, category: str, description: str, quantity: int,
               unit_price, status: str = "open") -> None:
    if db.scalar(select(Charge.id).where(Charge.source_ref == source_ref)):
        return
    price = Decimal(str(unit_price)).quantize(Decimal("0.01"))
    db.add(Charge(id=new_id("CH"), source_ref=source_ref, patient_id=patient_id, category=category,
                  description=description, quantity=quantity, unit_price=price, amount=price * quantity,
                  status=status, created_at=utcnow()))


def on_registered(db, data, _):
    """No account is needed before the first charge."""


def on_encounter_closed(db, data, _):
    add_charge(db, f"encounter:{data['encounter_id']}", data["patient_id"], "consultation",
               f"Consultation, {data['department'].replace('_', ' ')}", 1, CONSULTATION_FEE)


def on_result(db, data, _):
    add_charge(db, f"result:{data['result_ref']}", data["patient_id"], "lab", f"Lab test {data['test']}", 1,
               data.get("price", 0))


def on_dispensed(db, data, _):
    for item in data["items"]:
        add_charge(db, f"dispense:{data['prescription_id']}:{item['drug_id']}", data["patient_id"],
                   "pharmacy", f"Medicine {item['drug_id'].removeprefix('DR-')}", item["quantity"],
                   item["unit_price"])


def on_admitted(db, data, _):
    add_charge(db, f"admission:{data['admission_id']}", data["patient_id"], "stay",
               f"Ward stay, {data['ward'].replace('_', ' ')}", 1, data["daily_rate"], "accruing")


def stay_charge(db, data) -> Charge:
    charge = db.scalar(select(Charge).where(Charge.source_ref == f"admission:{data['admission_id']}")
                       .with_for_update())
    if charge is None:
        raise RuntimeError("admission event not processed yet")  # retried
    return charge


def on_discharged(db, data, _):
    """Last step of the admission saga: fix the stay charge and create the invoice."""
    charge = stay_charge(db, data)
    charge.quantity = data["days"]
    charge.unit_price = Decimal(str(data["daily_rate"])).quantize(Decimal("0.01"))
    charge.amount, charge.status = charge.unit_price * data["days"], "open"
    db.flush()
    create_invoice(db, data["patient_id"], "ipd")
    invoices_generated.add(1, {"type": "ipd"})


def on_admission_cancelled(db, data, _):
    """Compensation: the stay is not billed."""
    stay_charge(db, data).status = "void"


app = create_app("billing", [router], {
    "PatientRegistered": on_registered, "EncounterClosed": on_encounter_closed, "LabResultReady": on_result,
    "MedicationDispensed": on_dispensed, "PatientAdmitted": on_admitted, "PatientDischarged": on_discharged,
    "AdmissionCancelled": on_admission_cancelled})
