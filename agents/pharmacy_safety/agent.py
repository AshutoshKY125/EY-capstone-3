"""Pharmacy Safety: interaction, allergy, dose and stock warnings, each with its source."""
from itertools import combinations
from typing import Literal

from pydantic import BaseModel, Field

from agents.core.base import DISCLAIMER, AgentResult, AgentTask, retrieve, structured, use_tool

NAME = "pharmacy_safety"
DESCRIPTION = "Checks a prescription for interactions, allergies, dose range and stock. The pharmacist decides."
AUTONOMY = "L1 suggest"
SKILLS = {"medication_check": "List safety warnings for a prescription"}

# Allergy conflicts are decided by code: a missed one is the most dangerous error this agent can make.
ALLERGY_CLASSES = {"penicillin": {"DR-AMOX500"}, "nsaid": {"DR-IBUP400", "DR-ASPI75"}}
ALLERGY_SOURCE = {"penicillin": "Drug Interaction and Dosage Reference (synthetic), Penicillin allergy",
                  "nsaid": "Drug Interaction and Dosage Reference (synthetic), NSAID allergy"}

SYSTEM = """You help a pharmacist check a prescription against a reference.
- Report only interactions between two prescribed medicines, and doses outside the stated range, that the passages support.
- Each warning gives the exact source text from the passage's "source" field.
- Compare the dose and the daily total with the range. If the instruction cannot be read as a dose, report kind "dose" and say it is unclear.
- Report nothing when the passages support no warning. Do not repeat allergy warnings; they are checked separately.
- One short sentence per warning. The pharmacist decides what to do."""


class Warning_(BaseModel):
    kind: Literal["interaction", "dose"]
    severity: Literal["contraindicated", "major", "moderate", "minor"]
    medicines: list[str]
    message: str
    source: str


class Findings(BaseModel):
    warnings: list[Warning_] = Field(description="Empty when nothing is supported by the passages")


def allergy_warnings(items: list[dict], allergies: list[dict], names: dict[str, str]) -> list[dict]:
    found = []
    for allergy in allergies:
        for kind, drugs in ALLERGY_CLASSES.items():
            if kind not in allergy["substance"]:
                continue
            found += [{"kind": "allergy", "severity": "contraindicated", "medicines": [names.get(i["drug_id"], i["drug_id"])],
                       "message": f"{names.get(i['drug_id'], i['drug_id'])} conflicts with a recorded {allergy['severity']} {kind} allergy.",
                       "source": ALLERGY_SOURCE[kind]} for i in items if i["drug_id"] in drugs]
    return found


def handle(task: AgentTask) -> AgentResult:
    rx = use_tool(NAME, "emr.get_prescription", prescription_id=task.refs["prescription_id"])
    allergies = use_tool(NAME, "emr.get_allergies", patient_id=rx["patient_id"])
    drugs = {d["id"]: d for d in use_tool(NAME, "pharmacy.check_stock", drug_ids=[i["drug_id"] for i in rx["items"]])}
    names = {k: d["name"] for k, d in drugs.items()}
    warnings = allergy_warnings(rx["items"], allergies, names)

    queries = [f"{a} with {b} interaction" for a, b in combinations(names.values(), 2)][:6]
    queries += [f"{n} adult dose range" for n in names.values()]
    passages = {p["source"]: p for q in queries for p in retrieve(q, ["drug"], k=3)}
    found = structured(NAME, Findings, SYSTEM, {
        "prescription": [{"medicine": names.get(i["drug_id"], i["drug_id"]), "strength": drugs.get(i["drug_id"], {}).get("strength"),
                          "dose": i["dose"], "frequency": i["frequency"], "days": i["days"]} for i in rx["items"]],
        "passages": list(passages.values())})
    # A warning without a retrieved source is not shown.
    warnings += [w.model_dump() for w in found.warnings if w.source in passages]
    for i in rx["items"]:
        d = drugs.get(i["drug_id"])
        if d and d["stock"] < i["quantity"]:
            warnings.append({"kind": "stock", "severity": "moderate", "medicines": [d["name"]], "source": "Pharmacy stock",
                             "message": f"{d['name']}: {i['quantity']} needed, {d['stock']} in stock."})
    count = len(warnings)
    return AgentResult(
        agent=NAME, sources=sorted({w["source"] for w in warnings}),
        reply=f"{count} warning{'s' * (count != 1)} to review." if count else "No warnings found in the reference. Your own check still applies.",
        data={"warnings": warnings, "prescription_id": rx["id"], "disclaimer": DISCLAIMER})
