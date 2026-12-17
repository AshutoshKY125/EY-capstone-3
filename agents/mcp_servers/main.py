"""MCP servers: one per service, exposing a small set of typed tools.

Each tool checks the caller's role, then calls the service API with the caller's own token, so the
service applies its role and patient-scope checks again. No tool touches a database.
"""
import asyncio
import contextlib
import functools
import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import FastAPI
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.fastmcp.exceptions import ToolError

from common.auth import decode_token
from common.context import correlation_id
from common.errors import AppError, install_error_handlers
from common.http import call
from common.logging import log, setup_logging
from common.middleware import CorrelationIdMiddleware
from common.telemetry import setup_telemetry

HOSPITAL_TZ = ZoneInfo("Asia/Kolkata")
STAFF = ("doctor", "nurse", "service")


def server(name: str) -> FastMCP:
    return FastMCP(f"{name}-mcp", stateless_http=True, json_response=True)


servers = {n: server(n) for n in ("appointment", "patient", "emr", "lab", "pharmacy", "billing", "operations")}


def tool(name: str):
    """Registers a tool and runs it in a thread, so a slow service does not block the other tools."""
    def register(fn):
        @functools.wraps(fn)
        async def run(*args, **kwargs):
            return await asyncio.to_thread(fn, *args, **kwargs)
        servers[name].tool()(run)
        return fn
    return register


class Caller:
    def __init__(self, ctx: Context, *roles: str):
        headers = ctx.request_context.request.headers
        self.token = headers.get("authorization", "").removeprefix("Bearer ")
        correlation_id.set(headers.get("x-correlation-id", ""))
        try:
            self.claims = decode_token(self.token)
        except AppError as exc:
            raise ToolError(f"{exc.status}|{exc.code}|{exc.message}") from exc
        if self.claims["role"] not in roles:
            log("access.denied", "WARNING", user_role=self.claims["role"], resource="mcp_tool", audit=True, status=403)
            raise ToolError("403|AUTH_FORBIDDEN|You do not have permission to do this")

    def api(self, service: str, method: str, path: str, body=None, params=None):
        try:
            return call(service, method, path, self.token, json=body, params=params)
        except AppError as exc:
            raise ToolError(f"{exc.status}|{exc.code}|{exc.message}") from exc


def local(value: str) -> str:
    return datetime.fromisoformat(value).astimezone(HOSPITAL_TZ).strftime("%a %d %b, %I:%M %p")


def out(value) -> str:
    return json.dumps(value, default=str)


def confirmed_or_error(confirmed: bool) -> None:
    if confirmed is not True:
        raise ToolError("409|CONFIRMATION_REQUIRED|The patient has not confirmed this yet")


# ---- appointment ----------------------------------------------------------------------------------------------

@tool("appointment")
def list_departments(ctx: Context) -> str:
    """Departments that can be booked, with their codes."""
    rows = Caller(ctx, "patient", "receptionist").api("doctor_staff", "GET", "/v1/departments")["items"]
    return out([r for r in rows if r["code"] != "emergency"])


@tool("appointment")
def search_slots(ctx: Context, department: str, on: date, part_of_day: str = "any") -> str:
    """Free slots for a department code on a date. part_of_day is morning, afternoon or any."""
    caller = Caller(ctx, "patient", "receptionist")
    slots = caller.api("appointment", "GET", "/v1/appointments/slots",
                       params={"on": on.isoformat(), "department": department})["items"]
    doctors = {d["id"]: d["name"] for d in caller.api(
        "doctor_staff", "GET", "/v1/doctors", params={"department": department})["items"]}
    rows = []
    for s in slots:
        hour = datetime.fromisoformat(s["starts_at"]).astimezone(HOSPITAL_TZ).hour
        if part_of_day == "any" or (part_of_day == "morning") == (hour < 12):
            rows.append({"slot_id": s["id"], "when": local(s["starts_at"]), "doctor": doctors.get(s["doctor_id"], "")})
    return out(rows[:8])


@tool("appointment")
def list_my_appointments(ctx: Context) -> str:
    """The signed-in patient's upcoming appointments."""
    rows = Caller(ctx, "patient").api("appointment", "GET", "/v1/appointments",
                                      params={"status": "booked", "size": 20})["items"]
    return out([{"appointment_id": a["id"], "department": a["department"], "when": local(a["starts_at"])} for a in rows])


@tool("appointment")
def book_appointment(ctx: Context, slot_id: str, confirmed: bool) -> str:
    """Books a slot for the signed-in patient. Only after the patient has explicitly confirmed."""
    confirmed_or_error(confirmed)
    caller = Caller(ctx, "patient")
    a = caller.api("appointment", "POST", "/v1/appointments", {
        "patient_id": caller.claims["patient_id"], "slot_id": slot_id, "channel": "agent"})
    return out({"appointment_id": a["id"], "department": a["department"], "when": local(a["starts_at"])})


@tool("appointment")
def reschedule_appointment(ctx: Context, appointment_id: str, slot_id: str, confirmed: bool) -> str:
    """Moves an appointment. Only after the patient has explicitly confirmed."""
    confirmed_or_error(confirmed)
    a = Caller(ctx, "patient").api("appointment", "PUT", f"/v1/appointments/{appointment_id}",
                                   {"action": "reschedule", "slot_id": slot_id})
    return out({"appointment_id": a["id"], "department": a["department"], "when": local(a["starts_at"])})


@tool("appointment")
def cancel_appointment(ctx: Context, appointment_id: str, confirmed: bool) -> str:
    """Cancels an appointment. Only after the patient has explicitly confirmed."""
    confirmed_or_error(confirmed)
    a = Caller(ctx, "patient").api("appointment", "PUT", f"/v1/appointments/{appointment_id}", {"action": "cancel"})
    return out({"appointment_id": a["id"], "department": a["department"], "when": local(a["starts_at"])})


# ---- patient (minimal) ------------------------------------------------------------------------------------------

@tool("patient")
def get_patient_contact(ctx: Context, patient_id: str) -> str:
    """Whether the patient can be reached by phone and email. Values are masked."""
    p = Caller(ctx, "patient", "service").api("patient", "GET", f"/v1/patients/{patient_id}")
    return out({"patient_id": p["id"], "phone": f"•••••{p['phone'][-3:]}", "has_email": bool(p.get("email"))})


# ---- EMR ---------------------------------------------------------------------------------------------------------

@tool("emr")
def get_vitals(ctx: Context, encounter_id: str) -> str:
    """Latest vitals of an encounter."""
    e = Caller(ctx, *STAFF).api("emr", "GET", f"/v1/encounters/{encounter_id}")
    keep = ("temperature_c", "pulse", "systolic", "diastolic", "respiratory_rate", "spo2")
    latest = e["vitals"][-1] if e["vitals"] else None
    return out({"id": latest["id"], **{k: latest[k] for k in keep}} if latest else None)


@tool("emr")
def get_allergies(ctx: Context, patient_id: str) -> str:
    """Recorded allergies of a patient."""
    rows = Caller(ctx, *STAFF, "pharmacist").api("emr", "GET", "/v1/allergies", params={"patient_id": patient_id})["items"]
    return out([{"id": a["id"], "substance": a["substance"], "severity": a["severity"]} for a in rows])


@tool("emr")
def get_encounter(ctx: Context, encounter_id: str) -> str:
    """Everything recorded in an encounter, for a summary."""
    e = Caller(ctx, *STAFF).api("emr", "GET", f"/v1/encounters/{encounter_id}")
    return out({k: e[k] for k in ("id", "patient_id", "doctor_id", "department", "status", "checked_in_at", "started_at",
                                  "allergies", "vitals", "notes", "orders", "prescriptions", "admissions")})


@tool("emr")
def get_prescription(ctx: Context, prescription_id: str) -> str:
    """Medicines and dose instructions of a prescription."""
    p = Caller(ctx, *STAFF, "pharmacist").api("emr", "GET", f"/v1/prescriptions/{prescription_id}")
    return out({k: p[k] for k in ("id", "patient_id", "items", "status")})


@tool("emr")
def save_summary_draft(ctx: Context, encounter_id: str, kind: str, content: str, sources: list[str]) -> str:
    """Saves a summary as a draft. It has no effect until a doctor approves it."""
    d = Caller(ctx, "doctor", "service").api("emr", "POST", "/v1/documents", {
        "encounter_id": encounter_id, "kind": kind, "content": content, "sources": sources, "ai_generated": True})
    return out({"document_id": d["id"], "status": d["status"]})


# ---- lab ----------------------------------------------------------------------------------------------------------

@tool("lab")
def get_result(ctx: Context, order_id: str) -> str:
    """Results of a lab order with units, reference ranges and flags."""
    o = Caller(ctx, *STAFF).api("lab", "GET", f"/v1/lab/orders/{order_id}")
    keep = ("id", "test", "name", "value", "unit", "low", "high", "flag", "abnormal")
    return out({"order_id": o["id"], "patient_id": o["patient_id"], "doctor_id": o["doctor_id"], "status": o["status"],
                "results": [{k: r[k] for k in keep} for r in o["results"]]})


@tool("lab")
def get_reference_range(ctx: Context, test: str) -> str:
    """Reference and critical limits of a test."""
    rows = Caller(ctx, *STAFF, "lab_technician").api("lab", "GET", "/v1/lab/tests")["items"]
    return out(next((r for r in rows if r["code"] == test), None))


@tool("lab")
def notify_doctor(ctx: Context, order_id: str, doctor_id: str, alert_id: str) -> str:
    """Sends the urgent critical-value message to the ordering doctor. Repeating it has no effect."""
    Caller(ctx, "service").api("notification", "POST", "/v1/notifications", {
        "recipient_id": doctor_id, "template": "critical_value", "params": {"order_id": order_id}, "dedupe_key": alert_id})
    return out({"status": "accepted"})


@tool("lab")
def save_explanation_draft(ctx: Context, order_id: str, content: str, sources: list[str]) -> str:
    """Saves a patient explanation as a draft. The patient sees it only after a doctor releases it."""
    x = Caller(ctx, "doctor", "service").api("lab", "POST", f"/v1/lab/orders/{order_id}/explanation", {
        "content": content, "sources": sources, "ai_generated": True})
    return out({"explanation_id": x["id"], "status": x["status"]})


# ---- pharmacy -------------------------------------------------------------------------------------------------------

@tool("pharmacy")
def check_stock(ctx: Context, drug_ids: list[str]) -> str:
    """Name, category, strength and stock of the given medicines."""
    rows = Caller(ctx, "pharmacist", "doctor", "service").api("pharmacy", "GET", "/v1/stock", params={"size": 100})["items"]
    keep = ("id", "name", "category", "strength", "stock", "low")
    return out([{k: d[k] for k in keep} for d in rows if d["id"] in drug_ids])


# ---- billing ---------------------------------------------------------------------------------------------------------

BILLING = ("billing_officer", "patient", "service")


@tool("billing")
def get_invoice(ctx: Context, invoice_id: str) -> str:
    """An invoice with its items and balance."""
    i = Caller(ctx, *BILLING).api("billing", "GET", f"/v1/invoices/{invoice_id}")
    return out({"id": i["id"], "patient_id": i["patient_id"], "type": i["type"], "total": i["total"], "paid": i["paid"],
                "balance": round(i["total"] - i["paid"], 2), "status": i["status"],
                "items": [{k: c[k] for k in ("id", "category", "description", "quantity", "unit_price", "amount")}
                          for c in i["items"]]})


@tool("billing")
def get_charges(ctx: Context, patient_id: str) -> str:
    """Charges that are not on an invoice yet."""
    return out(Caller(ctx, *BILLING).api("billing", "GET", "/v1/charges", params={"patient_id": patient_id})["items"])


@tool("billing")
def precheck_claim(ctx: Context, invoice_id: str, documents: list[str], diagnosis_code: str | None = None) -> str:
    """Checks a claim against the insurer's rules. Does not submit it."""
    return out(Caller(ctx, "billing_officer", "service").api("billing", "POST", "/v1/claims/precheck", {
        "invoice_id": invoice_id, "documents": documents, "diagnosis_code": diagnosis_code}))


# ---- operations ------------------------------------------------------------------------------------------------------

@tool("operations")
def get_occupancy(ctx: Context) -> str:
    """Beds in use per ward."""
    return out(Caller(ctx, "administrator", "service").api("bed_ward", "GET", "/v1/wards/occupancy")["items"])


@tool("operations")
def get_waiting_times(ctx: Context) -> str:
    """Patients waiting now and average wait today, per department."""
    return out(Caller(ctx, "administrator", "service").api("emr", "GET", "/v1/encounters/waiting-times")["items"])


@tool("operations")
def get_stock_alerts(ctx: Context) -> str:
    """Medicines at or below their reorder level."""
    rows = Caller(ctx, "administrator", "service").api("pharmacy", "GET", "/v1/stock", params={"low_only": True})["items"]
    return out([{k: d[k] for k in ("id", "name", "stock", "reorder_level")} for d in rows])


@tool("operations")
def query_metrics(ctx: Context) -> str:
    """Appointments today and tomorrow and the 30-day no-show rate, per department."""
    return out(Caller(ctx, "administrator", "service").api("appointment", "GET", "/v1/appointments/statistics")["items"])


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI):
    async with contextlib.AsyncExitStack() as stack:
        for s in servers.values():
            await stack.enter_async_context(s.session_manager.run())
        yield


setup_logging()
_apps = {name: s.streamable_http_app() for name, s in servers.items()}
app = FastAPI(title="mcp-server", version="1.0.0", lifespan=lifespan)
app.add_middleware(CorrelationIdMiddleware)
install_error_handlers(app)


@app.get("/health")
async def health():
    return {"status": "ok", "servers": list(servers)}


@app.get("/ready")
async def ready():
    return {"status": "ready"}


for name, asgi in _apps.items():
    app.mount(f"/{name}", asgi)
setup_telemetry(app)
