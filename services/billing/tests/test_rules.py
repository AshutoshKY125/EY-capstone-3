from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace as NS

from app.documents import render
from app.main import check_claim, required_documents


def charge(category, amount):
    return NS(category=category, amount=Decimal(amount), description=category, quantity=1,
              unit_price=Decimal(amount))


def test_documents_depend_on_the_invoice():
    assert set(required_documents("opd", {"consultation"})) == {"id_proof", "insurance_card"}
    assert {"discharge_summary", "admission_note", "lab_reports"} <= set(required_documents("ipd", {"lab"}))


def test_complete_claim_has_no_findings():
    invoice = NS(type="opd", total=Decimal("600"))
    assert check_claim(invoice, [charge("consultation", "600")], ["id_proof", "insurance_card"], "J18.9") == []


def test_wrong_total_and_code_are_reported():
    found = check_claim(NS(type="opd", total=Decimal("601")), [charge("consultation", "600")],
                        ["id_proof", "insurance_card"], "99")
    assert {f["type"] for f in found} == {"coding", "amount"}


def test_invoice_pdf_is_created():
    invoice = NS(id="INV-1", patient_id="P-1", created_at=datetime(2026, 12, 17), type="opd", total=Decimal("600"))
    assert render(invoice, [charge("consultation", "600")]).startswith(b"%PDF")
