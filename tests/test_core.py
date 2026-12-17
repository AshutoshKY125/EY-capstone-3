"""Test point A: sign-in, access control, booking rules and event flow through the gateway."""
import base64
import json
from concurrent.futures import ThreadPoolExecutor

from conftest import eventually, free_slot


def test_unauthenticated_and_forged_tokens_are_rejected(api):
    assert api(None).get("/v1/patients").status_code == 401
    header, payload, signature = api.token("patient1").split(".")
    claims = json.loads(base64.urlsafe_b64decode(payload + "=="))
    claims["role"] = "administrator"
    forged = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    response = api.raw(f"{header}.{forged}.{signature}").get("/v1/patients")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_INVALID"


def test_client_credentials_endpoint_is_not_public(api):
    assert api(None).post("/v1/auth/token", json={}).status_code == 404


def test_patient_cannot_read_another_patient_and_it_is_audited(api):  # T2
    assert api("patient1").get("/v1/patients/P-1001").status_code == 200
    assert api("patient1").get("/v1/patients/P-1002").status_code == 403
    denied = api("admin").get("/v1/operations/patient/audit", params={"outcome": "denied"}).json()["items"]
    assert any(d["user_id"] == "patient1" and d["resource_id"] == "P-1002" for d in denied)


def test_minimal_view_hides_contact_details(api):
    body = api("pharmacist").get("/v1/patients/P-1001").json()
    assert set(body) == {"id", "name", "age", "gender"}


def test_duplicate_registration_is_refused(api, new_patient):
    again = {k: new_patient[k] for k in ("name", "date_of_birth", "gender", "phone")} | {"consent": True}
    again["name"] = again["name"].upper()
    response = api("reception").post("/v1/patients", json=again)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "DUPLICATE_PATIENT"


def test_twenty_parallel_bookings_give_one_success(api):  # T1
    client, slot = api("reception"), free_slot(api, "dermatology")
    with ThreadPoolExecutor(20) as pool:
        codes = list(pool.map(lambda n: client.post("/v1/appointments", json={
            "patient_id": f"P-{1010 + n}", "slot_id": slot}).status_code, range(20)))
    assert sorted(codes) == [201] + [409] * 19


def test_cancelled_slot_is_offered_to_the_waiting_list(api):
    client, slot = api("reception"), free_slot(api, "neurology")
    waiting = client.post("/v1/waiting-list", json={"patient_id": "P-1050", "department": "neurology"}).json()
    booked = client.post("/v1/appointments", json={"patient_id": "P-1051", "slot_id": slot}).json()
    assert client.put(f"/v1/appointments/{booked['id']}", json={"action": "cancel"}).status_code == 200
    entries = client.get("/v1/waiting-list", params={"size": 100}).json()["items"]
    entry = next(e for e in entries if e["status"] == "offered" and e["offered_slot_id"] == slot)
    assert entry["id"] == waiting["id"]
    assert client.post("/v1/appointments", json={"patient_id": "P-1050", "slot_id": slot}).status_code == 201


def test_booking_event_marks_the_slot_in_the_doctor_service(api):
    client, slot = api("reception"), free_slot(api, "ent")
    assert client.post("/v1/appointments", json={"patient_id": "P-1060", "slot_id": slot}).status_code == 201
    eventually(lambda: client.get(f"/v1/slots/{slot}").json()["status"] == "booked")
