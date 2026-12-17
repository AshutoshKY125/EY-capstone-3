"""Billing and Insurance: explains bills and pre-checks claims, using only invoice data."""
import re

from pydantic import BaseModel, Field

from agents.billing_insurance import foundry
from agents.core.base import AgentResult, AgentTask, Approval, retrieve, structured, use_tool
from common.errors import AppError

NAME = "billing_insurance"
DESCRIPTION = "Explains invoices in plain language and lists what an insurance claim still needs."
AUTONOMY = "L2 officer approves submission"
SKILLS = {"explain_bill": "Explain an invoice in plain language", "claim_precheck": "List missing claim documents and coding issues"}

SYSTEM = """You explain a hospital bill in plain language.
- Use only the invoice and tariff passages. Copy every amount exactly as given, as "INR" and the number. Do not calculate new amounts.
- Say what each group of items is for, then the total and the balance.
- Do not comment on the patient's health and do not guess why a test or medicine was needed.
- At most 120 words, no headings."""


class BillText(BaseModel):
    explanation: str = Field(description="Plain-language explanation")


def amounts(text: str) -> set[float]:
    """Every number written after INR."""
    return {float(n.replace(",", "")) for n in re.findall(r"(?:INR|₹)\s?(\d[\d,]*(?:\.\d+)?)", text)}


def handle(task: AgentTask) -> AgentResult:
    invoice = use_tool(NAME, "billing.get_invoice", invoice_id=task.refs["invoice_id"])
    if task.intent == "claim_precheck":
        return precheck(task, invoice)

    passages = retrieve("consultation tests medicines ward charges tariff", ["billing"], k=2)
    hosted = task.refs.get("host") == "foundry"
    if hosted and not foundry.available():
        raise AppError(503, "CONFIG_ERROR", "The Foundry-hosted agent is not configured here")
    text = foundry.explain(invoice["id"]) if hosted else structured(
        NAME, BillText, SYSTEM, {"invoice": invoice, "tariff": passages}).explanation
    known = {invoice["total"], invoice["balance"], invoice["paid"]} | {i[k] for i in invoice["items"] for k in ("amount", "unit_price")}
    if not amounts(text) <= known or invoice["total"] not in amounts(text):
        # An amount that is not on the invoice: list the items instead.
        text = "Your bill contains: " + "; ".join(f"{i['description']}, INR {i['amount']:,.2f}" for i in invoice["items"])
        text += f". The total is INR {invoice['total']:,.2f} and the balance is INR {invoice['balance']:,.2f}."
    return AgentResult(agent=NAME, reply=text, sources=[invoice["id"], *(p["source"] for p in passages)],
                       data={"invoice_id": invoice["id"], "total": invoice["total"], "balance": invoice["balance"],
                             "host": "foundry" if hosted else "self"})


def precheck(task: AgentTask, invoice: dict) -> AgentResult:
    documents, code = task.refs.get("documents", []), task.refs.get("diagnosis_code")
    check = use_tool(NAME, "billing.precheck_claim", invoice_id=invoice["id"], documents=documents, diagnosis_code=code)
    passages = retrieve("claim documents and coding rules", ["billing"], k=2)
    sources = [invoice["id"], *(p["source"] for p in passages)]
    if not check["ready"]:
        items = "; ".join(f"{f['item'].replace('_', ' ')} ({f['reason'].rstrip('.').lower()})" for f in check["findings"])
        return AgentResult(agent=NAME, reply=f"The claim is not ready. Still needed: {items}.", sources=sources, data=check)
    return AgentResult(
        agent=NAME, reply="Nothing is missing. Approve to submit the claim.", sources=sources, data=check,
        approval=Approval(kind="claim", role="billing_officer", title=f"Claim for invoice {invoice['id']}",
                          content=f"Invoice total INR {invoice['total']:,.2f}. Documents: {', '.join(documents).replace('_', ' ')}. "
                                  f"Diagnosis code: {code}.",
                          action={"invoice_id": invoice["id"], "documents": documents, "diagnosis_code": code,
                                  "patient_id": invoice["patient_id"]}))
