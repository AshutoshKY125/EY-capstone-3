"""Lab Results: alerts the doctor to critical values (L3) and drafts a patient explanation (L2)."""
from pydantic import BaseModel, Field

from agents.core.base import AgentResult, AgentTask, Approval, retrieve, structured, use_tool
from agents.guardrails.rules import screen_output
from common.errors import AppError

NAME = "lab_results"
DESCRIPTION = "Alerts the ordering doctor to critical values and drafts a patient explanation for release."
AUTONOMY = "L3 critical alert, L2 explanation"
SKILLS = {"critical_alert": "Send the critical-value alert to the ordering doctor",
          "explain_result": "Draft a plain-language explanation for the doctor to release"}

SYSTEM = """You explain lab results to a patient in plain, calm language. A doctor reviews your text first.
- For each test say what it measures and whether the value is below, within or above the usual range. Copy the number and unit exactly.
- Use only the data and reference passages. Do not name a disease or condition, guess a cause, or say what the patient has.
- Do not advise on medicines, diet or treatment. End by saying that the doctor will explain what the result means for them.
- At most 120 words, no headings."""


class ExplanationDraft(BaseModel):
    explanation: str = Field(description="Text addressed to the patient as 'you'")


def handle(task: AgentTask) -> AgentResult:
    if task.intent == "critical_alert":
        # No model is involved: a critical alert must be fast and must not depend on one.
        use_tool(NAME, "lab.notify_doctor", order_id=task.refs["order_id"], doctor_id=task.refs["doctor_id"],
                 alert_id=task.refs["alert_id"])
        return AgentResult(agent=NAME, reply="The ordering doctor has been alerted.", data={"alert_id": task.refs["alert_id"]})

    order = use_tool(NAME, "lab.get_result", order_id=task.refs["order_id"])
    if order["status"] != "completed":
        raise AppError(409, "INVALID_STATE", "The results are not complete yet")
    results = [{k: r[k] for k in ("id", "name", "value", "unit", "low", "high", "flag")} for r in order["results"]]
    passages = retrieve(" ".join(r["name"] for r in results), ["lab"])
    text = structured(NAME, ExplanationDraft, SYSTEM, {"results": results, "reference": passages}).explanation
    if any(f"{r['value']:g}" not in text for r in results) or screen_output(NAME, text, order["patient_id"]) != "ok":
        # A wrong number or diagnostic wording: use a fixed text that states only the facts.
        position = {"low": "below", "critical_low": "below", "high": "above", "critical_high": "above"}
        text = " ".join(f"Your {r['name'].lower()} is {r['value']:g} {r['unit']}, {position.get(r['flag'], 'within')} the usual "
                        f"range of {r['low']:g} to {r['high']:g}." for r in results)
        text += " Your doctor will explain what this means for you."
    sources = [r["id"] for r in results] + [p["source"] for p in passages[:2]]
    saved = use_tool(NAME, "lab.save_explanation_draft", order_id=order["order_id"], content=text, sources=sources)
    return AgentResult(
        agent=NAME, reply="The explanation is ready for your review.", sources=sources,
        data={"explanation_id": saved["explanation_id"], "content": text,
              "abnormal": [r["name"] for r in results if r["flag"] != "normal"]},
        approval=Approval(kind="explanation", role="doctor", assignee=order["doctor_id"], content=text,
                          title=f"Result explanation for lab order {order['order_id']}",
                          action={"explanation_id": saved["explanation_id"], "patient_id": order["patient_id"]}))
