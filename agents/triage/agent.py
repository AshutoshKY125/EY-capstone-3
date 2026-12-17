"""Triage Assistant: suggests urgency and department with reasons. Rules decide emergencies, not the model."""
from typing import Literal

from pydantic import BaseModel, Field

from agents.core.base import DISCLAIMER, AgentResult, AgentTask, retrieve, structured, use_tool
from agents.guardrails.rules import EMERGENCY_ADVICE, mask, red_flags

NAME = "triage"
DESCRIPTION = "Suggests an urgency level and department from symptoms and vitals. Never a diagnosis."
AUTONOMY = "L1 suggest"
SKILLS = {"triage": "Suggest urgency and department for a nurse to accept or change"}
LEVELS = ["routine", "soon", "urgent", "immediate"]

SYSTEM = """You help a triage nurse. From the symptoms, vitals and protocol, suggest an urgency and a department.
- Use only the protocol passages to choose the urgency. When unsure between two levels, choose the higher one.
- Give two to four short reasons that quote what was reported or measured.
- Do not name or imply a disease or condition, and do not suggest treatment or medicines."""


class Suggestion(BaseModel):
    urgency: Literal["routine", "soon", "urgent", "immediate"]
    department: Literal["general_medicine", "cardiology", "dermatology", "orthopaedics", "paediatrics", "gynaecology",
                        "neurology", "ent", "emergency"]
    reasons: list[str] = Field(description="Two to four observations, no disease names")


def vital_rules(v: dict | None) -> tuple[str, list[str]]:
    """Lowest urgency the measured vitals allow, from the protocol."""
    if not v:
        return "routine", []
    immediate = [(v["spo2"] < 90, "Oxygen saturation below 90 percent"), (v["systolic"] < 90, "Systolic pressure below 90"),
                 (v["pulse"] > 140 or v["pulse"] < 40, "Pulse outside 40 to 140"), (v["respiratory_rate"] > 30, "Breathing rate above 30")]
    urgent = [(v["spo2"] <= 93, "Oxygen saturation 90 to 93 percent"), (v["temperature_c"] >= 39.5, "Temperature 39.5 C or more"),
              (v["pulse"] > 120, "Pulse above 120"), (v["systolic"] > 180, "Systolic pressure above 180")]
    for level, checks in (("immediate", immediate), ("urgent", urgent)):
        if reasons := [text for hit, text in checks if hit]:
            return level, reasons
    return "routine", []


def handle(task: AgentTask) -> AgentResult:
    flags = red_flags(task.text)
    encounter = task.refs.get("encounter_id")
    vitals = use_tool(NAME, "emr.get_vitals", encounter_id=encounter) if encounter else None
    floor, vital_reasons = vital_rules(vitals)
    if flags or floor == "immediate":
        reasons = [f"Red flag reported: {f.replace('_', ' ')}" for f in flags] + vital_reasons
        return AgentResult(agent=NAME, reply=EMERGENCY_ADVICE, sources=["Triage Protocol (synthetic), Immediate signs"], data={
            "urgency": "immediate", "department": "emergency", "reasons": reasons, "red_flags": flags or ["vital_signs"],
            "decided_by": "rule", "disclaimer": DISCLAIMER})

    passages = retrieve(task.text, ["triage"], k=5)
    s = structured(NAME, Suggestion, SYSTEM, {"symptoms": mask(task.text), "vitals": vitals, "protocol": passages})
    urgency = max(s.urgency, floor, key=LEVELS.index)
    department = "emergency" if urgency == "immediate" else s.department
    return AgentResult(
        agent=NAME, sources=[p["source"] for p in passages[:3]],
        reply=f"Suggested urgency: {urgency}. Suggested department: {department.replace('_', ' ')}. " + " ".join(
            r.rstrip(".") + "." for r in [*vital_reasons, *s.reasons]),
        data={"urgency": urgency, "department": department, "reasons": [*vital_reasons, *s.reasons], "red_flags": [],
              "decided_by": "model", "disclaimer": DISCLAIMER})
