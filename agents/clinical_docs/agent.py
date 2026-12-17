"""Clinical Documentation: drafts encounter and discharge summaries from recorded data only."""
from typing import Literal

from pydantic import BaseModel, Field

from agents.core.base import AgentResult, AgentTask, Approval, structured, use_tool
from common.errors import AppError

NAME = "clinical_docs"
DESCRIPTION = "Drafts encounter and discharge summaries from recorded data, with a source for each statement."
AUTONOMY = "L2 doctor approves"
SKILLS = {"encounter_summary": "Draft an encounter summary", "discharge_summary": "Draft a discharge summary"}

SYSTEM = """You draft a {kind} for a doctor to edit and approve.
- Use only the records in the data. Each statement lists the ids of the records that support it.
- Copy diagnoses, values and medicines exactly as recorded. Add no interpretation, cause, advice or prognosis.
- Leave out anything that is not recorded. Do not write that something is normal unless its flag says so.
- Use the sections in this order and skip empty ones. One fact per statement, in plain clinical language."""


class Statement(BaseModel):
    section: Literal["Reason for visit", "Findings", "Diagnosis", "Tests", "Medicines", "Stay", "Plan"]
    text: str
    record_ids: list[str] = Field(description="Ids of the supporting records")


class Summary(BaseModel):
    statements: list[Statement]


def records(task: AgentTask) -> tuple[dict, dict[str, dict]]:
    """The encounter as a flat list of records. Only the current note is used, and no names are included."""
    e = use_tool(NAME, "emr.get_encounter", encounter_id=task.refs["encounter_id"])
    if not e["notes"]:
        raise AppError(409, "INVALID_STATE", "Record the consultation notes first")
    found = {e["id"]: {"type": "visit", "department": e["department"], "checked_in": e["checked_in_at"]}}
    note = e["notes"][0]
    found[note["id"]] = {"type": "note", **{k: note[k] for k in ("complaints", "diagnosis", "plan")}}
    if e["vitals"]:
        v = e["vitals"][-1]
        found[v["id"]] = {"type": "vitals", **{k: v[k] for k in ("temperature_c", "pulse", "systolic", "diastolic",
                                                                 "respiratory_rate", "spo2")}}
    for a in e["allergies"]:
        found[a["id"]] = {"type": "allergy", "substance": a["substance"], "severity": a["severity"]}
    for p in e["prescriptions"]:
        found[p["id"]] = {"type": "prescription", "status": p["status"], "items": p["items"]}
    for order in e["orders"]:
        if order["results"]:
            for r in use_tool(NAME, "lab.get_result", order_id=order["id"])["results"]:
                found[r["id"]] = {"type": "lab_result", **{k: r[k] for k in ("name", "value", "unit", "flag")}}
    for a in e["admissions"]:
        found[a["admission_id"]] = {"type": "admission", "ward": a["ward"], "admitted": a["admitted_at"],
                                    "discharged": a["discharged_at"]}
    return e, found


def handle(task: AgentTask) -> AgentResult:
    encounter, found = records(task)
    kind = task.intent
    draft = structured(NAME, Summary, SYSTEM.format(kind=kind.replace("_", " ")),
                       {"records": [{"id": k, **v} for k, v in found.items()]})
    # A statement that cites no known record is dropped, so nothing unsupported reaches the doctor.
    kept = [s for s in draft.statements if s.record_ids and all(i in found for i in s.record_ids)]
    if not kept:
        raise AppError(502, "LLM_BAD_OUTPUT", "The draft could not be matched to the records. Try again")
    lines, section = [], None
    for s in kept:
        if s.section != section:
            lines.append(f"{chr(10) if lines else ''}{s.section}")
            section = s.section
        lines.append(f"- {s.text.rstrip('.')}. [{', '.join(s.record_ids)}]")
    content, sources = "\n".join(lines), sorted({i for s in kept for i in s.record_ids})
    saved = use_tool(NAME, "emr.save_summary_draft", encounter_id=encounter["id"], kind=kind, content=content, sources=sources)
    return AgentResult(
        agent=NAME, reply="The draft is ready for your review.", sources=sources,
        data={"document_id": saved["document_id"], "content": content, "dropped": len(draft.statements) - len(kept)},
        approval=Approval(kind="summary", role="doctor", assignee=encounter["doctor_id"], content=content,
                          title=f"{kind.replace('_', ' ').capitalize()} for encounter {encounter['id']}",
                          action={"document_id": saved["document_id"], "patient_id": encounter["patient_id"]}))
