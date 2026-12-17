"""Test point B: scenarios 2, 3 and 4 without agents, plus failure handling (T3 to T5)."""
import json
import os
import secrets
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

from conftest import eventually, free_slot

ROOT = Path(__file__).parents[1]
local_only = pytest.mark.skipif("GATEWAY_URL" in os.environ and "127.0.0.1" not in os.environ["GATEWAY_URL"],
                                reason="stops and starts local containers")
NOTE = {"complaints": "Synthetic complaint text", "diagnosis": "Synthetic finding", "plan": "Review in a week"}


def ok(response, code=200):
    assert response.status_code == code, response.text
    return response.json()


def compose(*args):
    subprocess.run(["docker", "compose", *args], cwd=ROOT, check=True, capture_output=True)


def publish_raw(topic: str, payload: str):
    """Puts a message on a topic directly, bypassing the outbox and its validation."""
    script = ('rabbitmqadmin -u "$RABBITMQ_DEFAULT_USER" -p "$RABBITMQ_DEFAULT_PASS" publish '
              f'exchange={topic} routing_key=any payload_encoding=string payload="$1"')
    compose("exec", "-T", "broker", "sh", "-c", script, "sh", payload)


def consultation(api, patient_id: str):
    """Books, checks in and starts a consultation. Returns the encounter id and the doctor's client."""
    reception = api("reception")
    booking = ok(reception.post("/v1/appointments", json={
        "patient_id": patient_id, "slot_id": free_slot(api, "general_medicine")}), 201)
    ok(reception.post(f"/v1/appointments/{booking['id']}/checkin"))
    doctor = api("doctor" + str(int(booking["doctor_id"][2:])))
    encounter = eventually(lambda: next((e for e in ok(doctor.get("/v1/encounters", params={
        "patient_id": patient_id}))["items"] if e["appointment_id"] == booking["id"]), None))
    ok(api("nurse").post(f"/v1/encounters/{encounter['id']}/vitals", json={
        "temperature_c": 37.1, "pulse": 78, "systolic": 122, "diastolic": 80, "respiratory_rate": 16,
        "spo2": 98}), 201)
    ok(doctor.post(f"/v1/encounters/{encounter['id']}/start"))
    return encounter["id"], doctor


def lab_result(api, doctor, encounter_id: str, test: str, value: float):
    order = ok(doctor.post(f"/v1/encounters/{encounter_id}/orders", json={"tests": [test]}), 201)["id"]
    lab = api("lab")
    eventually(lambda: lab.get(f"/v1/lab/orders/{order}").status_code == 200)
    ok(lab.post(f"/v1/lab/orders/{order}/collect"))
    return order, ok(lab.post(f"/v1/lab/orders/{order}/results", json={
        "results": [{"test": test, "value": value}]}), 201)


def prescribe_and_dispense(api, doctor, encounter_id: str, drug: str, quantity: int):
    rx = ok(doctor.post("/v1/prescriptions", json={"encounter_id": encounter_id, "items": [
        {"drug_id": drug, "dose": "1 unit", "frequency": "twice daily", "days": 5, "quantity": quantity}]}), 201)
    pharmacist = api("pharmacist")
    eventually(lambda: pharmacist.post(f"/v1/pharmacy/queue/{rx['id']}/verify", json={
        "decision": "approve"}).status_code == 200)
    ok(pharmacist.post("/v1/dispense", json={"prescription_id": rx["id"]}), 201)
    return rx["id"]


def test_scenario_2_walk_in_to_paid_invoice(api, new_patient):
    pid = new_patient["id"]
    encounter, doctor = consultation(api, pid)
    _, results = lab_result(api, doctor, encounter, "HB", 10.4)
    assert results["results"][0]["flag"] == "low"
    prescribe_and_dispense(api, doctor, encounter, "DR-PARA500", 10)
    note = ok(doctor.post(f"/v1/encounters/{encounter}/notes", json=NOTE), 201)
    assert doctor.post(f"/v1/encounters/{encounter}/notes", json=NOTE).status_code == 422
    amended = ok(doctor.post(f"/v1/encounters/{encounter}/notes", json={
        **NOTE, "amendment_reason": "Typing error"}), 201)
    assert (note["version"], amended["version"]) == (1, 2)
    ok(doctor.post(f"/v1/encounters/{encounter}/close"))

    billing = api("billing")
    eventually(lambda: len(ok(billing.get("/v1/charges", params={"patient_id": pid}))["items"]) == 3)
    invoice = ok(billing.post("/v1/invoices", json={"patient_id": pid}), 201)
    assert invoice["total"] == 600 + 180 + 10 * 2 == sum(i["amount"] for i in invoice["items"])
    assert billing.get(f"/v1/invoices/{invoice['id']}/pdf").content.startswith(b"%PDF")
    paid = ok(billing.post(f"/v1/invoices/{invoice['id']}/payments", json={"amount": 800, "method": "upi"}), 201)
    assert paid["status"] == "paid"


def test_scenario_3_critical_value_reaches_the_doctor(api):  # T4
    encounter, doctor = consultation(api, "P-1001")
    started = time.time()
    order, results = lab_result(api, doctor, encounter, "K", 6.9)
    assert results["results"][0]["flag"] == "critical_high"
    eventually(lambda: any(n["urgent"] and order in n["message"] and n["status"] == "sent"
                           for n in ok(doctor.get("/v1/notifications"))["items"]), 60)
    assert time.time() - started < 60

    alert = next(a for a in ok(doctor.get("/v1/lab/critical-alerts"))["items"] if a["order_id"] == order)
    assert ok(doctor.post(f"/v1/lab/critical-alerts/{alert['id']}/acknowledge"))["status"] == "acknowledged"

    patient = api("patient1")
    assert patient.get(f"/v1/lab/orders/{order}").json()["error"]["code"] == "NOT_RELEASED"
    draft = ok(doctor.post(f"/v1/lab/orders/{order}/explanation", json={
        "content": "Your potassium is higher than usual. Your doctor will explain the next step."}), 201)
    ok(doctor.post(f"/v1/lab/explanations/{draft['id']}/review", json={"decision": "approve"}))
    assert ok(patient.get(f"/v1/lab/orders/{order}"))["explanations"][0]["status"] == "released"


def test_scenario_4_admission_to_claim(api, new_patient):
    pid, nurse, billing = new_patient["id"], api("nurse"), api("billing")
    admission = ok(nurse.post("/v1/admissions", json={"patient_id": pid, "ward": "private"}), 201)
    assert nurse.post("/v1/admissions", json={"patient_id": pid, "ward": "general"}).status_code == 409
    eventually(lambda: ok(billing.get("/v1/charges", params={"patient_id": pid}))["items"])
    assert billing.post("/v1/invoices", json={"patient_id": pid}).status_code == 409
    ok(nurse.post(f"/v1/admissions/{admission['id']}/discharge"))
    invoice = eventually(lambda: ok(billing.get("/v1/invoices", params={"patient_id": pid}))["items"])[0]
    assert (invoice["type"], invoice["total"]) == ("ipd", 5200)

    check = ok(billing.post("/v1/claims/precheck", json={"invoice_id": invoice["id"],
                                                         "documents": ["id_proof"]}))  # T7
    assert {f["item"] for f in check["findings"]} == {
        "insurance_card", "discharge_summary", "admission_note", "diagnosis_code"}
    claim = {"invoice_id": invoice["id"], "diagnosis_code": "J18.9", "documents": [
        "id_proof", "insurance_card", "discharge_summary", "admission_note"]}
    assert ok(billing.post("/v1/claims", json=claim), 201)["status"] == "accepted"


def test_cancelled_admission_is_not_billed(api, new_patient):
    pid, nurse, billing = new_patient["id"], api("nurse"), api("billing")
    admission = ok(nurse.post("/v1/admissions", json={"patient_id": pid, "ward": "general"}), 201)
    eventually(lambda: ok(billing.get("/v1/charges", params={"patient_id": pid}))["items"])
    ok(nurse.post(f"/v1/admissions/{admission['id']}/cancel"))
    eventually(lambda: not ok(billing.get("/v1/charges", params={"patient_id": pid}))["items"])


@pytest.mark.parametrize("user,method,path", [
    ("patient1", "get", "/v1/encounters"), ("patient1", "get", "/v1/beds"),
    ("receptionist", "get", "/v1/encounters"), ("lab", "get", "/v1/invoices"),
    ("pharmacist", "get", "/v1/encounters"), ("sre", "get", "/v1/patients"),
    ("nurse", "post", "/v1/prescriptions"), ("billing", "get", "/v1/lab/orders")])
def test_role_matrix_is_enforced(api, user, method, path):
    client = api("reception" if user == "receptionist" else user)
    body = {"json": {"encounter_id": "E-1", "items": [{"drug_id": "x", "dose": "1", "frequency": "1",
                                                       "days": 1, "quantity": 1}]}} if method == "post" else {}
    assert getattr(client, method)(path, **body).status_code == 403


@local_only
def test_notification_outage_loses_and_repeats_nothing(api, new_patient):  # T3
    compose("stop", "notification-service")
    try:
        booking = ok(api("reception").post("/v1/appointments", json={
            "patient_id": new_patient["id"], "slot_id": free_slot(api, "cardiology")}), 201)
        assert booking["status"] == "booked"
    finally:
        compose("start", "notification-service")

    def confirmations():
        try:
            items = api("admin").get("/v1/notifications", params={"size": 100}).json().get("items", [])
        except ValueError:
            return []
        return [n for n in items if n["recipient_id"] == new_patient["id"]
                and n["template"] == "appointment_confirmed" and n["status"] == "sent"]
    eventually(confirmations, 60)
    time.sleep(3)
    assert len(confirmations()) == 1


@local_only
def test_malformed_event_is_dead_lettered_and_others_continue(api, new_patient):  # T5
    admin = api("admin")

    def failed():
        return ok(admin.get("/v1/operations/billing/failed-work"))["total"]
    before = failed()
    publish_raw("bed-events", '{"event_type": "PatientAdmitted", "broken": true}')
    eventually(lambda: failed() == before + 1)
    admission = ok(api("nurse").post("/v1/admissions", json={"patient_id": new_patient["id"], "ward": "maternity"}), 201)
    eventually(lambda: ok(api("billing").get("/v1/charges", params={"patient_id": new_patient["id"]}))["items"])
    ok(api("nurse").post(f"/v1/admissions/{admission['id']}/discharge"))  # repeated runs must not fill the ward


@local_only
def test_duplicate_event_has_one_effect(api):
    pid, rx = f"P-{secrets.token_hex(4).upper()}", f"RX-{secrets.token_hex(4).upper()}"
    event = json.dumps({
        "event_id": str(uuid.uuid4()), "event_type": "MedicationDispensed", "event_version": 1,
        "occurred_at": datetime.now(timezone.utc).isoformat(), "producer": "test", "correlation_id": "c-test",
        "data": {"patient_id": pid, "prescription_id": rx, "encounter_id": "E-1",
                 "items": [{"drug_id": "DR-PARA500", "quantity": 1, "unit_price": 2.0}]}})
    publish_raw("pharmacy-events", event)
    publish_raw("pharmacy-events", event)
    charges = lambda: ok(api("billing").get("/v1/charges", params={"patient_id": pid}))["items"]  # noqa: E731
    eventually(charges)
    time.sleep(2)
    assert len(charges()) == 1
