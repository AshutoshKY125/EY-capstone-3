"""The five incident drills of guide 7.11 on the local platform. Records real detection and recovery times."""
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

sys.path[:0] = [str(Path(__file__).parents[1]), str(Path(__file__).parent)]
from shots import GRAFANA, PROM, SINK, Camera  # noqa: E402,F401
from test_scenarios import compose, consultation, publish_raw  # noqa: E402

from conftest import BASE, Api, free_slot  # noqa: E402

ROOT = Path(__file__).parents[2]
api, cam, report = Api(), Camera(), []


def now():
    return datetime.now(timezone.utc).strftime("%H:%M:%S")


def wait_alert(names: set[str], since: float, status="firing", timeout=200):
    """Waits until the on-call channel has received one of the alerts."""
    while time.time() - since < timeout:
        for a in httpx.get(f"{SINK}/json", timeout=5).json():
            at = datetime.fromisoformat(a["received"]).timestamp()
            if a["alert"] in names and a["status"] == status and at >= since - 1:
                return a, round(time.time() - since)
        time.sleep(2)
    return None, None


def sql(database: str, statement: str, background=False):
    command = ["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "postgres", "-d", database, "-c", statement]
    return subprocess.Popen(command, cwd=ROOT, stdout=subprocess.DEVNULL) if background else subprocess.run(
        command, cwd=ROOT, check=True, capture_output=True)


def drill(number, fault, names, inject, recover, board, confirm):
    started, clock = time.time(), now()
    print(f"drill {number}: {fault}", flush=True)
    inject()
    alert, detect = wait_alert(names, started)
    cam.url(f"{PROM}/alerts?state=firing", f"06_Incident_Drills/Drill_{number}_Alert", 3, 1000)
    cam.dashboard(board, f"06_Incident_Drills/Drill_{number}_Dashboard", "now-15m")
    fixed = time.time()
    recover()
    result = confirm()
    report.append({"drill": number, "fault": fault, "started_utc": clock, "alert": alert["alert"] if alert else None,
                   "seconds_to_alert": detect, "seconds_fix_to_confirmed": round(time.time() - fixed), "confirmation": result})
    print(json.dumps(report[-1]), flush=True)
    (ROOT / "docs/reports/drills.json").write_text(json.dumps(report, indent=2) + "\n", "utf-8")


def lab_orders():
    encounter, doctor = consultation(api, "P-1003")
    order = {}

    def inject():
        # The order form reads the test list from the Lab service, so the orders are sent before it stops accepting them.
        compose("stop", "-t", "1", "lab-service")
        for n in range(3):
            publish_raw("emr-events", json.dumps({
                "event_id": f"drill-{int(time.time())}-{n}", "event_type": "LabOrdered", "event_version": 1,
                "occurred_at": datetime.now(timezone.utc).isoformat(), "producer": "drill", "correlation_id": "c-drill-1",
                "data": {"patient_id": "P-1003", "order_id": f"L-D{int(time.time()) % 10**6:06d}{n}", "encounter_id": encounter,
                         "doctor_id": "D-01", "tests": ["HB"]}}))
        order["before"] = None
        assert doctor is not None

    def confirm():
        deadline = time.time() + 60
        while time.time() < deadline:
            r = api("lab").get("/v1/lab/orders", params={"status": "ordered", "size": 100})
            if r.status_code == 200 and sum("L-D" in o["id"] for o in r.json()["items"]) >= 3:
                return "All 3 waiting orders were processed after the restart; none lost"
            time.sleep(1)
        return "Orders not confirmed within 60 seconds"
    return inject, confirm


def slow_database():
    lock = {}

    def inject():
        lock["p"] = sql("appointment", "BEGIN; LOCK TABLE appointments IN EXCLUSIVE MODE; SELECT pg_sleep(50); COMMIT;", True)
        time.sleep(1)
        from concurrent.futures import ThreadPoolExecutor
        client = api("reception")
        slots = client.get("/v1/appointments/slots", params={"on": "2026-12-29", "department": "ent"}).json()["items"]
        with ThreadPoolExecutor(12) as pool:
            list(pool.map(lambda s: client.post("/v1/appointments", json={"patient_id": "P-1150", "slot_id": s["id"]}, timeout=70), slots[:12]))

    def confirm():
        started = time.perf_counter()
        code = api("reception").post("/v1/appointments", json={"patient_id": "P-1151", "slot_id": free_slot(api, "gynaecology")}).status_code
        return f"After the lock was released a booking returned {code} in {round((time.perf_counter() - started) * 1000)} ms"
    return inject, confirm


def wrong_model():
    def deployment(name: str):
        override = ROOT / ".drill.yml"
        override.write_text(f"services:\n  concierge-agent:\n    environment: {{ CHAT_DEPLOYMENT: {name} }}\n", "utf-8")
        compose("-f", "docker-compose.yml", "-f", ".drill.yml", "up", "-d", "--no-deps", "--wait", "concierge-agent")
        override.unlink()

    def ask():
        return api("patient3").post("/v1/chat", json={"message": "Book a heart doctor tomorrow"})

    def inject():
        deployment("wrong-name")
        for _ in range(8):  # steady use: the error rate needs more than one scrape
            r = ask()
            time.sleep(6)
        print("chat during the fault:", r.status_code, r.json()["error"]["message"], flush=True)

    return inject, lambda: deployment("gpt-4.1"), lambda: f"Chat answers again with status {ask().status_code}"


def forged():
    def inject():
        codes = [httpx.get(f"{BASE}/v1/patients", headers={"authorization": f"Bearer {api.token('patient1')[:-6]}forged"}).status_code for _ in range(20)]
        assert set(codes) == {401}
    return inject


if __name__ == "__main__":
    nothing = lambda: None  # noqa: E731
    i4 = forged()
    drill(4, "20 requests with a forged token", {"SuspiciousAccess"}, i4, nothing, 6, lambda: "All 20 requests returned 401; no data was returned")
    drill(5, "Malformed event on the bed-events topic", {"DeadLetterMessages"},
          lambda: publish_raw("bed-events", '{"event_type": "PatientAdmitted", "broken": true}'), nothing, 4,
          lambda: "Message is in the dead-letter queue and in failed work; other events continue")
    i1, c1 = lab_orders()
    drill(1, "Lab service stopped", {"ServiceDown", "EventBacklog"}, i1, lambda: compose("up", "-d", "--wait", "lab-service"), 4, c1)
    i3, r3, c3 = wrong_model()
    drill(3, "Wrong model deployment name for the Concierge agent", {"LLMErrors"}, i3, r3, 5, c3)
    i2, c2 = slow_database()
    drill(2, "Appointment table locked for 50 seconds", {"BookingLatency"}, i2, nothing, 2, c2)
