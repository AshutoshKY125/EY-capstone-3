"""Acceptance criteria of guide section 2 and the role matrix of 6.2 that no other test covers."""
import base64
import json
import os
import secrets
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from test_agents import task
from test_scenarios import NOTE, compose, consultation, local_only, ok, publish_raw

from conftest import BASE, eventually, free_slot

ROOT = Path(__file__).parents[1]

# Guide 6.2, one readable collection per column. "." means the role may read it.
COLUMNS = {"patient": "/v1/patients", "appointment": "/v1/appointments", "emr": "/v1/encounters", "lab": "/v1/lab/orders",
           "pharmacy": "/v1/stock", "billing": "/v1/invoices", "beds": "/v1/beds"}
MATRIX = {  # patient, appointment, emr, lab, pharmacy, billing, beds
    "patient1": "..-.-.-", "reception": "..----.", "doctor1": ".....-.", "nurse": ".....-.", "lab": ".--.---",
    "pharmacist": ".---.--", "billing": "..---.-", "admin": "..--...", "sre": "-------"}


@pytest.mark.parametrize("user", MATRIX)
def test_role_matrix_matches_the_guide(api, user):
    # Patients and pharmacists have limited EMR rights (own summaries, prescriptions), so the full list is refused.
    got = "".join("-" if api(user).get(path).status_code == 403 else "." for path in COLUMNS.values())
    assert got == MATRIX[user], dict(zip(COLUMNS, got, strict=True))


def test_slots_are_created_blocked_and_queried(api):  # DOC-1
    admin, day = api("admin"), date.today() + timedelta(days=40)
    ok(admin.post("/v1/slots", json={"doctor_id": "D-07", "from_date": str(day), "days": 1}), 201)
    query = {"on": str(day), "department": "orthopaedics"}
    slots = [s for s in ok(admin.get("/v1/slots", params=query))["items"] if s["doctor_id"] == "D-07"]
    assert len(slots) == 8
    assert ok(admin.post("/v1/slots", json={"doctor_id": "D-07", "from_date": str(day), "days": 1}), 201)["created"] == 0
    target = next(s for s in slots if s["status"] == "free")["id"]
    ok(admin.put(f"/v1/slots/{target}", json={"status": "blocked"}))
    bookable = ok(api("reception").get("/v1/appointments/slots", params=query))["items"]
    assert target not in {s["id"] for s in bookable}
    assert api("reception").post("/v1/appointments", json={"patient_id": "P-1070", "slot_id": target}).status_code == 409
    ok(admin.put(f"/v1/slots/{target}", json={"status": "free"}))
    assert api("nurse").post("/v1/slots", json={"doctor_id": "D-07", "from_date": str(day)}).status_code == 403


def test_patient_updates_contact_details_and_it_is_audited(api):  # PAT-2
    patient = api("patient3")
    ok(patient.put("/v1/patients/P-1003", json={"address": "12 Test Street"}))
    records = ok(api("admin").get("/v1/operations/patient/audit", params={"patient_id": "P-1003"}))["items"]
    assert any(r["action"] == "update" and r["user_id"] == "patient3" for r in records)
    assert patient.put("/v1/patients/P-1001", json={"address": "x"}).status_code == 403


def test_reschedule_releases_the_old_slot(api):  # APP-2
    client, old = api("reception"), free_slot(api, "gynaecology")
    a = ok(client.post("/v1/appointments", json={"patient_id": "P-1071", "slot_id": old}), 201)
    new = free_slot(api, "gynaecology")
    moved = ok(client.put(f"/v1/appointments/{a['id']}", json={"action": "reschedule", "slot_id": new}))
    assert moved["slot_id"] == new
    assert ok(client.post("/v1/appointments", json={"patient_id": "P-1072", "slot_id": old}), 201)["slot_id"] == old


def test_low_stock_is_reported_once(api):  # PHA-1
    pharmacist = api("pharmacist")
    drug = lambda: next(d for d in ok(pharmacist.get("/v1/stock", params={"size": 100}))["items"] if d["id"] == "DR-INSG100")  # noqa: E731
    if (gap := 24 - drug()["stock"]) > 0:
        ok(pharmacist.post("/v1/stock/DR-INSG100/receive", json={"quantity": gap}))
    quantity = drug()["stock"] - 20  # exactly the reorder level
    before = sum(n["template"] == "stock_low" for n in ok(pharmacist.get("/v1/notifications", params={"size": 100}))["items"])
    encounter, doctor = consultation(api, "P-1002")
    rx = ok(doctor.post("/v1/prescriptions", json={"encounter_id": encounter, "items": [
        {"drug_id": "DR-INSG100", "dose": "10 units", "frequency": "once daily", "days": 5, "quantity": quantity}]}), 201)["id"]
    eventually(lambda: pharmacist.post(f"/v1/pharmacy/queue/{rx}/verify", json={"decision": "approve"}).status_code == 200)
    ok(pharmacist.post("/v1/dispense", json={"prescription_id": rx}), 201)
    assert drug()["stock"] == 20 and drug()["low"]
    eventually(lambda: sum(n["template"] == "stock_low" for n in ok(
        pharmacist.get("/v1/notifications", params={"size": 100}))["items"]) == before + 1)


def test_transfer_moves_the_patient_and_frees_the_bed(api, new_patient):  # BED-1
    nurse = api("nurse")
    a = ok(nurse.post("/v1/admissions", json={"patient_id": new_patient["id"], "ward": "paediatric"}), 201)
    free = ok(nurse.get("/v1/beds", params={"ward": "icu", "status": "free"}))["items"][0]["id"]
    moved = ok(nurse.post(f"/v1/admissions/{a['id']}/transfer", json={"bed_id": free}))
    assert (moved["bed_id"], moved["ward"]) == (free, "icu")
    states = {b["id"]: b["status"] for b in ok(nurse.get("/v1/beds"))["items"]}
    assert states[free] == "occupied" and states[a["bed_id"]] == "free"
    assert nurse.post("/v1/admissions", json={"patient_id": "P-1090", "ward": "icu", "bed_id": free}).status_code == 409
    ok(nurse.post(f"/v1/admissions/{a['id']}/cancel"))


def test_reminders_are_due_24_and_2_hours_before(api, new_patient):  # NOT-1
    slot = free_slot(api, "paediatrics")
    days = (date.today() + timedelta(days=n) for n in range(3, 60))  # later than both reminders
    slot = next(s for day in days for s in ok(api("reception").get("/v1/appointments/slots", params={
        "on": str(day), "department": "paediatrics"}))["items"])
    ok(api("reception").post("/v1/appointments", json={"patient_id": new_patient["id"], "slot_id": slot["id"]}), 201)
    start = datetime.fromisoformat(slot["starts_at"])

    def reminders():
        rows = ok(api("admin").get("/v1/notifications", params={"size": 100}))["items"]
        return {n["template"]: start - datetime.fromisoformat(n["due_at"]) for n in rows
                if n["recipient_id"] == new_patient["id"] and n["template"].startswith("reminder")}
    assert eventually(lambda: len(r := reminders()) == 2 and r) == {"reminder_24h": timedelta(hours=24), "reminder_2h": timedelta(hours=2)}


def test_rejected_draft_has_no_effect(api, new_patient):
    encounter, doctor = consultation(api, new_patient["id"])
    ok(doctor.post(f"/v1/encounters/{encounter}/notes", json=NOTE), 201)
    draft = task(doctor, "encounter_summary", encounter_id=encounter)
    path = f"/v1/approvals/{draft['approval_id']}"
    assert doctor.post(path, json={"decision": "rejected"}).status_code == 422, "a reason is required"
    assert api("doctor3").post(path, json={"decision": "approved"}).status_code == 403, "only the assigned doctor decides"
    ok(doctor.post(path, json={"decision": "rejected", "reason": "Not accurate"}))
    assert ok(doctor.get(f"/v1/encounters/{encounter}"))["documents"][0]["status"] == "rejected"


def test_preferences_need_consent(api):
    patient, body = api("patient3"), {"language": "English", "reminder_channel": "email"}
    assert patient.put("/v1/preferences", json=body | {"consent": False}).status_code == 422
    ok(patient.put("/v1/preferences", json=body | {"consent": True}))
    assert ok(patient.get("/v1/preferences"))["reminder_channel"] == "email"


def test_sre_sees_no_patient_content(api):
    rows = ok(api("sre").get("/v1/notifications", params={"size": 100}))["items"]
    assert rows and all("message" not in r and not r["recipient_id"].startswith("P-") for r in rows)


def test_large_request_is_refused(api):
    try:
        assert api("reception").post("/v1/patients", content=b"x" * 1_100_000).status_code == 413
    except (httpx.ReadError, httpx.WriteError):
        pass  # the web front end closes the connection before the upload ends, which also refuses it


def _env(name: str) -> str:
    return next(line.split("=", 1)[1] for line in (ROOT / ".env").read_text().splitlines() if line.startswith(f"{name}="))


@local_only
def test_expired_token_is_rejected():
    import jwt
    from cryptography.hazmat.primitives import serialization
    key = serialization.load_pem_private_key(base64.b64decode(_env("JWT_PRIVATE_KEY_B64")), None)
    public = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    now = int(time.time())
    token = jwt.encode({"iss": "smart-hospital-identity", "aud": "smart-hospital", "sub": "admin", "role": "administrator",
                        "iat": now - 7200, "exp": now - 3600}, key, algorithm="RS256", headers={"kid": public["n"][:16]})
    assert httpx.get(f"{BASE}/v1/patients", headers={"authorization": f"Bearer {token}"}).status_code == 401


@local_only
def test_five_wrong_passwords_lock_the_account():
    codes = [httpx.post(f"{BASE}/v1/auth/login", json={"username": "doctor18", "password": "wrong"}).status_code for _ in range(5)]
    right = httpx.post(f"{BASE}/v1/auth/login", json={"username": "doctor18", "password": _env("DEMO_PASSWORD")})
    assert codes == [401] * 5 and right.status_code == 401
    psql("identity", "UPDATE users SET locked_until = NULL WHERE username = 'doctor18'")


def psql(database: str, statement: str) -> str:
    import subprocess
    return subprocess.run(["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "postgres", "-d", database, "-tAc", statement],
                          cwd=ROOT, capture_output=True, text=True).stderr


@local_only
def test_audit_records_cannot_be_changed():
    assert "append-only" in psql("patient", "UPDATE audit_log SET user_id = 'x' WHERE id = 1")
    assert "append-only" in psql("patient", "DELETE FROM audit_log WHERE id = 1")


@local_only
def test_no_show_is_recorded(api):
    a = ok(api("reception").post("/v1/appointments", json={"patient_id": "P-1073", "slot_id": free_slot(api, "ent")}), 201)
    path = f"/v1/appointments/{a['id']}"
    assert api("reception").put(path, json={"action": "no_show"}).status_code == 422, "the visit is in the future"
    psql("appointment", f"UPDATE appointments SET slot_start = now() - interval '1 hour' WHERE id = '{a['id']}'")
    assert ok(api("reception").put(path, json={"action": "no_show"}))["status"] == "no_show"


@local_only
def test_failed_delivery_is_retried(api, new_patient):  # NOT-1
    sent = lambda: next((n for n in ok(api("admin").get("/v1/notifications", params={"size": 100}))["items"]  # noqa: E731
                         if n["recipient_id"] == new_patient["id"] and n["template"] == "admitted"), None)
    compose("stop", "-t", "1", "patient-service")
    try:  # the contact lookup fails while the Patient service is down
        event = {"event_id": str(uuid.uuid4()), "event_type": "PatientAdmitted", "event_version": 1, "producer": "test",
                 "occurred_at": datetime.now(timezone.utc).isoformat(), "correlation_id": "c-test", "data": {
                     "patient_id": new_patient["id"], "admission_id": f"AD-{secrets.token_hex(4)}", "bed_id": "B-X", "ward": "general", "daily_rate": 1}}
        publish_raw("bed-events", json.dumps(event))
        eventually(lambda: (n := sent()) and n["attempts"] >= 1 and n["status"] == "pending", 40)
    finally:
        compose("up", "-d", "--wait", "patient-service")
    final = eventually(lambda: (n := sent()) and n["status"] == "sent" and n, 60)
    assert final["attempts"] >= 2


@local_only
def test_dead_lettered_event_is_replayed(api):
    """A discharge arrives without its admission, fails five times, and is replayed after the cause is fixed."""
    pid, admission = f"P-{secrets.token_hex(4).upper()}", f"AD-{secrets.token_hex(4).upper()}"
    data = {"patient_id": pid, "admission_id": admission, "bed_id": "B-X", "ward": "general", "daily_rate": 1800}

    def send(kind: str, extra: dict) -> str:
        event_id = str(uuid.uuid4())
        publish_raw("bed-events", json.dumps({"event_id": event_id, "event_type": kind, "event_version": 1, "producer": "test",
                                              "occurred_at": datetime.now(timezone.utc).isoformat(), "correlation_id": "c-test", "data": data | extra}))
        return event_id
    event_id, admin = send("PatientDischarged", {"days": 2}), api("admin")
    work = eventually(lambda: next((w for w in ok(admin.get("/v1/operations/billing/failed-work", params={"size": 50}))["items"]
                                    if w["reference"] == event_id), None), 60)
    assert work["can_redrive"] and work["error_code"] == "EVENT_DEAD_LETTER"
    path = f"/v1/operations/billing/failed-work/{work['id']}/redrive"
    assert admin.post(path).status_code == 502, "the cause is not fixed yet"
    send("PatientAdmitted", {})
    eventually(lambda: ok(api("billing").get("/v1/charges", params={"patient_id": pid}))["items"])
    assert ok(admin.post(path))["status"] == "resolved"
    assert ok(api("billing").get("/v1/invoices", params={"patient_id": pid}))["items"][0]["total"] == 3600
    assert admin.post(path).status_code == 409, "an item is replayed once"


@local_only
@pytest.mark.skipif(os.environ.get("CRITICAL_ACK_MINUTES") is None, reason="needs a short acknowledgement time, see HOW_TO_TEST")
def test_late_acknowledgement_raises_the_sev1_alert(api):  # scenario 3, step 5
    from test_scenarios import lab_result

    def late() -> float:
        rows = httpx.get("http://127.0.0.1:18092/api/v1/query", params={
            "query": 'sum(sh_lab_critical_alerts{status="late"})'}).json()["data"]["result"]
        return float(rows[0]["value"][1]) if rows else 0

    def delivered():
        """The message for the alert that is firing now. It may have been sent for an earlier late value."""
        rows = [a for a in httpx.get("http://127.0.0.1:18095/json").json() if a["alert"] == "CriticalLabAlertLate"]
        return rows[-1] if rows and rows[-1]["status"] == "firing" else None
    before = late()
    encounter, doctor = consultation(api, "P-1002")
    lab_result(api, doctor, encounter, "K", 6.7)
    eventually(lambda: late() > before, 120)
    assert eventually(delivered, 60)["severity"] == "sev1"
