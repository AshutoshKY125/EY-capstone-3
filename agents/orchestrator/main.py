"""Orchestrator API: chat, agent tasks, the approval queue and event-driven agent work."""
import asyncio
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from langgraph.types import Command
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from agents.core.base import AgentTask, caller_token
from agents.orchestrator.a2a_client import delegate
from agents.orchestrator.graph import record_decision, workflow
from agents.orchestrator.models import AgentOutput, AgentRun, ApprovalTask, ChatSession, Preference
from common.audit import audit
from common.auth import User, current_user, deny, require_role
from common.context import new_id, utcnow
from common.db import FailedWork, SessionLocal, get_db, paginate
from common.errors import AppError, conflict, not_found
from common.http import call, service_token
from common.logging import log
from common.service import create_app

router = APIRouter(prefix="/v1", tags=["agents"])

TASK_ROLES = {
    "triage": {"nurse", "doctor"}, "encounter_summary": {"doctor"}, "discharge_summary": {"doctor"},
    "explain_result": {"doctor"}, "medication_check": {"pharmacist"}, "explain_bill": {"billing_officer", "patient"},
    "claim_precheck": {"billing_officer"}, "operations_brief": {"administrator"}}
NEEDED_REF = {"encounter_summary": "encounter_id", "discharge_summary": "encounter_id", "explain_result": "order_id",
              "medication_check": "prescription_id", "explain_bill": "invoice_id", "claim_precheck": "invoice_id"}


class ChatIn(BaseModel):
    session_id: str | None = Field(None, max_length=40)
    message: str = Field("", max_length=1500)
    choice: int | None = Field(None, ge=0, le=1, description="Index of the option the patient confirms")


class Refs(BaseModel):
    encounter_id: str | None = Field(None, pattern=r"^E-[0-9A-F]{4,12}$")
    order_id: str | None = Field(None, pattern=r"^L-[0-9A-F]{4,12}$")
    prescription_id: str | None = Field(None, pattern=r"^RX-[0-9A-F]{4,12}$")
    invoice_id: str | None = Field(None, pattern=r"^INV-[0-9A-F]{4,12}$")
    patient_id: str | None = Field(None, pattern=r"^P-[0-9A-F]{4,12}$")
    documents: list[str] = Field(default=[], max_length=20)
    diagnosis_code: str | None = Field(None, max_length=10)
    host: Literal["self", "foundry"] | None = None


class TaskIn(BaseModel):
    task: Literal["triage", "encounter_summary", "discharge_summary", "explain_result", "medication_check", "explain_bill",
                  "claim_precheck", "operations_brief"]
    text: str = Field("", max_length=3000)
    refs: Refs = Refs()


class DecisionIn(BaseModel):
    decision: Literal["approved", "rejected"]
    content: str | None = Field(None, min_length=10, max_length=12000)
    reason: str | None = Field(None, max_length=300)


class PreferenceIn(BaseModel):
    language: str = Field(max_length=20)
    reminder_channel: Literal["sms", "email"]
    consent: Literal[True]


def person(user: User) -> dict:
    return {"id": user.id, "role": user.role, "patient_id": user.patient_id}


def run(thread: str, values: Any, token: str) -> dict:
    reset = caller_token.set(token)
    try:
        return workflow().invoke(values, {"configurable": {"thread_id": thread}})
    finally:
        caller_token.reset(reset)


def view(state: dict) -> dict:
    result = state.get("result") or {}
    return {"status": state["status"], "reply": state["reply"], "options": [o["label"] for o in state.get("options") or []],
            "sources": result.get("sources", []), "data": result.get("data", {}), "rule": result.get("rule"),
            "agent": result.get("agent"), "approval_id": state.get("approval_id")}


# ---- chat and tasks -------------------------------------------------------------------------------------------

@router.post("/chat")
def chat(body: ChatIn, user: User = Depends(current_user), db=Depends(get_db)):
    if not body.message.strip() and body.choice is None:
        raise AppError(422, "VALIDATION_ERROR", "Type a message")
    if body.session_id:
        session = db.get(ChatSession, body.session_id)
        if session is None:
            raise not_found("Conversation")
        if session.user_id != user.id:
            deny(user, "conversation", body.session_id, "own_conversations_only")
    else:
        session = ChatSession(id=new_id("CH"), user_id=user.id, created_at=utcnow())
        db.add(session)
        db.commit()
    db.close()
    state = run(f"chat:{session.id}", {"intent": "chat", "text": body.message.strip(), "choice": body.choice, "refs": {},
                                       "user": person(user)}, user.token)
    return {"session_id": session.id, **view(state)}


@router.post("/agent-tasks")
def agent_task(body: TaskIn, user: User = Depends(current_user)):
    if user.role not in TASK_ROLES[body.task]:
        deny(user, "agent_task", body.task, "role_not_allowed")
    refs = body.refs.model_dump(exclude_none=True)
    needed = NEEDED_REF.get(body.task)
    if needed and needed not in refs:
        raise AppError(422, "VALIDATION_ERROR", f"{needed} is required")
    if body.task == "triage" and len(body.text.strip()) < 5:
        raise AppError(422, "VALIDATION_ERROR", "Describe the symptoms")
    state = run(f"task:{new_id('T')}", {"intent": body.task, "text": body.text.strip(), "refs": refs, "user": person(user),
                                        "choice": None}, user.token)
    if body.task == "medication_check":
        store_output(body.task, refs["prescription_id"], view(state))
    return view(state)


@router.get("/agent-results/{kind}/{ref}")
def agent_result(kind: Literal["medication_check", "explain_bill"], ref: str, user: User = Depends(current_user),
                 db=Depends(get_db)):
    if user.role not in TASK_ROLES[kind]:
        deny(user, "agent_result", ref, "role_not_allowed")
    output = db.get(AgentOutput, (kind, ref))
    if output is None:
        raise not_found("Result")
    user.check_patient(output.result.get("patient_id"), "billing")
    return output.result


def store_output(kind: str, ref: str, result: dict) -> None:
    with SessionLocal() as db:
        db.merge(AgentOutput(kind=kind, ref=ref, result=result, created_at=utcnow()))
        db.commit()


# ---- approval queue -------------------------------------------------------------------------------------------

@router.get("/approvals")
def approvals(status: str = "pending", page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
              user: User = Depends(require_role("doctor", "nurse", "billing_officer")), db=Depends(get_db)):
    query = select(ApprovalTask).where(
        ApprovalTask.role == user.role, ApprovalTask.status == status,
        or_(ApprovalTask.assignee.is_(None), ApprovalTask.assignee == user.staff_id)).order_by(ApprovalTask.created_at.desc())
    result = paginate(db, query, page, size, lambda t: {
        "id": t.id, "agent": t.agent, "kind": t.kind, "title": t.title, "content": t.content, "status": t.status,
        "patient_id": t.action.get("patient_id"), "created_at": t.created_at, "expires_at": t.expires_at})
    audit(db, user, "read", "approval_queue", status)
    db.commit()
    return result


@router.post("/approvals/{task_id}")
def decide(task_id: str, body: DecisionIn, user: User = Depends(require_role("doctor", "nurse", "billing_officer")),
           db=Depends(get_db)):
    task = db.get(ApprovalTask, task_id, with_for_update=True)
    if task is None:
        raise not_found("Task")
    if task.role != user.role or (task.assignee and task.assignee != user.staff_id):
        db.rollback()
        deny(user, "approval", task_id, "not_assigned")
    if task.status != "pending" or task.expires_at < utcnow():
        raise conflict("This task has already been decided or has expired", "APPROVAL_EXPIRED")
    if body.decision == "rejected" and not body.reason:
        raise AppError(422, "VALIDATION_ERROR", "Give a reason")
    outcome = body.decision
    if task.kind != "escalation":
        try:
            resume(task.thread_id, {"outcome": outcome, "content": body.content}, user.token)
        except AppError as exc:
            if exc.code != "INVALID_STATE":
                raise  # the task stays pending and can be decided again
            log("approval.handled_elsewhere", target=task.agent)  # reviewed on the record itself
    task.status, task.decided_by, task.decided_at, task.reason = outcome, user.id, utcnow(), body.reason
    audit(db, user, outcome, "agent_approval", task_id, task.action.get("patient_id"), "human_approval")
    db.commit()
    record_decision(task, outcome)
    if task.kind == "explanation" and outcome == "approved":
        notify(task.action["patient_id"], "explanation_released", {}, task_id)
    return {"id": task_id, "status": outcome}


def resume(thread: str, decision: dict, token: str) -> dict:
    config = {"configurable": {"thread_id": thread}}
    if workflow().get_state(config).next == ("execute",):  # an earlier attempt failed after the decision
        workflow().update_state(config, {"decision": decision}, as_node="wait_approval")
        return run(thread, None, token)
    return run(thread, Command(resume=decision), token)


def notify(recipient: str, template: str, params: dict, key: str) -> None:
    try:
        call("notification", "POST", "/v1/notifications", json={
            "recipient_id": recipient, "template": template, "params": params, "dedupe_key": key})
    except AppError:
        log("notification.request_failed", "ERROR", error_code="DEP_UNAVAILABLE", operation=template)


def expire_tasks() -> None:
    """A task nobody decided is closed, recorded as failed work and sent to the administrator."""
    with SessionLocal() as db:
        overdue = db.scalars(select(ApprovalTask).where(ApprovalTask.status == "pending", ApprovalTask.expires_at < utcnow())
                             .with_for_update(skip_locked=True).limit(20)).all()
        for task in overdue:
            if task.kind != "escalation":
                resume(task.thread_id, {"outcome": "expired"}, "")
            task.status, task.decided_at = "expired", utcnow()
            db.add(FailedWork(kind="approval_expired", reference=task.id, error_code="APPROVAL_EXPIRED"))
            log("approval.expired", "ERROR", target=task.agent, error_code="APPROVAL_EXPIRED")
        db.commit()
    for task in overdue:
        record_decision(task, "expired")
        notify("ST-admin", "approval_expired", {"task_id": task.id}, task.id)


async def watch_approvals() -> None:
    await asyncio.to_thread(workflow)  # creates the checkpoint tables at start
    while True:
        try:
            await asyncio.to_thread(expire_tasks)
        except Exception as exc:
            log("approval.watch_failed", "ERROR", exc_info=(type(exc), exc, exc.__traceback__))
        await asyncio.sleep(30)


# ---- memory and usage -----------------------------------------------------------------------------------------

@router.get("/preferences")
def read_preferences(user: User = Depends(current_user), db=Depends(get_db)):
    p = db.get(Preference, user.id)
    return {"language": p.language, "reminder_channel": p.reminder_channel, "consent_at": p.consent_at} if p else {}


@router.put("/preferences")
def save_preferences(body: PreferenceIn, user: User = Depends(current_user), db=Depends(get_db)):
    db.merge(Preference(user_id=user.id, language=body.language, reminder_channel=body.reminder_channel, consent_at=utcnow()))
    db.commit()
    return {"language": body.language, "reminder_channel": body.reminder_channel}


@router.get("/agent-tasks/runs")
def runs(page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=100),
         _: User = Depends(require_role("administrator", "sre")), db=Depends(get_db)):
    return paginate(db, select(AgentRun).order_by(AgentRun.at.desc()), page, size, lambda r: {
        c.name: getattr(r, c.name) for c in AgentRun.__table__.columns})


# ---- events --------------------------------------------------------------------------------------------------

def as_service(intent: str, refs: dict, text: str = "") -> dict:
    state = run(f"event:{intent}:{next(iter(refs.values()))}", {
        "intent": intent, "text": text, "refs": refs, "choice": None, "user": {"id": "agents-service", "role": "service"}},
        service_token())
    return view(state)


def on_critical(db, data, _):
    """The Notification service also alerts the doctor; the shared message key makes the second one harmless."""
    reset = caller_token.set(service_token())
    try:
        delegate(AgentTask(intent="critical_alert", role="service", refs={k: data[k] for k in ("order_id", "doctor_id", "alert_id")}))
    finally:
        caller_token.reset(reset)


def on_result(db, data, _):
    """Drafts one explanation per order, when its last result is in."""
    order_id = data["order_id"]
    if db.get(AgentOutput, ("explain_result", order_id)):
        return
    if call("lab", "GET", f"/v1/lab/orders/{order_id}")["status"] != "completed":
        return
    db.add(AgentOutput(kind="explain_result", ref=order_id, result={}, created_at=utcnow()))
    db.flush()  # the key stops a parallel event for the same order
    as_service("explain_result", {"order_id": order_id})


def on_prescription(db, data, _):
    store_output("medication_check", data["prescription_id"], as_service("medication_check", {
        "prescription_id": data["prescription_id"]}))


def on_invoice(db, data, _):
    """Last steps of the discharge chain: documentation, then billing explanation, then notification."""
    if data["type"] != "ipd":
        return
    result = as_service("explain_bill", {"invoice_id": data["invoice_id"]})
    store_output("explain_bill", data["invoice_id"], result | {"patient_id": data["patient_id"]})
    notify(data["patient_id"], "bill_explained", {"invoice_id": data["invoice_id"]}, f"bill:{data['invoice_id']}")


app = create_app("agents", [router], {
    "CriticalLabValueDetected": on_critical, "LabResultReady": on_result, "PrescriptionIssued": on_prescription,
    "InvoiceGenerated": on_invoice}, [watch_approvals])
