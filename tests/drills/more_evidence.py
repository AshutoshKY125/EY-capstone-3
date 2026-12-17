"""Evidence that the drills did not cover: the DatabasePressure alert, the crashed replica (T8) and one trace per drill.

    python tests/drills/more_evidence.py database
    python tests/drills/more_evidence.py replica 1766000000 1766000200   # start and end of the T8 run, epoch seconds
    python tests/drills/more_evidence.py traces
"""
import json
import subprocess
import sys
import time
import urllib.parse
from datetime import datetime

import httpx
from run_drills import ROOT, cam, wait_alert
from shots import GRAFANA, PROM, Camera

# Window of each drill on 17 December 2026 (UTC) and a trace that shows its fault.
DRILLS = {
    1: ("11:23:00", "11:27:00", '{ name = "event.consume" && span.event_type = "LabOrdered" }'),
    2: ("11:28:40", "11:31:00", '{ resource.service.name = "appointment-service" && name =~ "POST.*" && duration > 2s }'),
    3: ("11:25:00", "11:28:50", '{ name = "llm.call" && status = error }'),
    4: ("11:21:50", "11:22:38", '{ resource.service.name = "api-gateway" && span.http.status_code = 401 }'),
    5: ("11:22:39", "11:23:20", '{ name = "event.consume" && status = error }'),
}


def database(cam: Camera) -> None:
    """Opens idle connections until more than 80 percent of the limit are in use."""
    started = time.time()
    holder = subprocess.Popen(["docker", "compose", "exec", "-T", "postgres", "sh", "-c",
                               "for i in $(seq 135); do psql -U postgres -c 'select pg_sleep(150)' >/dev/null 2>&1 & done; wait"], cwd=ROOT)
    alert, seconds = wait_alert({"DatabasePressure"}, started, timeout=240)
    report = {"fault": "135 extra connections held for 150 seconds", "alert": alert and alert["alert"], "seconds_to_alert": seconds}
    if alert:
        cam.url(f"{PROM}/alerts?state=firing", "04_Alerts/DatabasePressure_Alert", 3)
    holder.wait()
    (ROOT / "docs/reports/database_pressure.json").write_text(json.dumps(report, indent=2) + "\n", "utf-8")
    print(report)


def replica(cam: Camera, start: int, end: int) -> None:
    cam.dashboard(1, "06_Incident_Drills/T8_Replica_Restart_Dashboard", str(start * 1000), str(end * 1000))


def traces(cam: Camera) -> None:
    for number, (begin, finish, query) in DRILLS.items():
        start, end = (int(datetime.fromisoformat(f"2026-12-17T{t}+00:00").timestamp()) for t in (begin, finish))
        found = httpx.get(f"{GRAFANA}/api/datasources/proxy/uid/tempo/api/search", timeout=30,
                          params={"q": query, "limit": 20, "start": start, "end": end}).json().get("traces") or []
        print("drill", number, "traces found:", len(found))
        if not found:
            continue
        pane = {"a": {"datasource": "tempo", "range": {"from": str(start * 1000), "to": str(end * 1000)}, "queries": [
            {"refId": "A", "datasource": {"type": "tempo", "uid": "tempo"}, "queryType": "traceql",
             "query": max(found, key=lambda t: t.get("durationMs", 0))["traceID"]}]}}
        cam.url(f"{GRAFANA}/explore?schemaVersion=1&panes={urllib.parse.quote(json.dumps(pane))}", f"06_Incident_Drills/Drill_{number}_Trace", 7)


if __name__ == "__main__":
    action, *times = sys.argv[1:]
    {"database": database, "replica": replica, "traces": traces}[action](cam, *map(int, times))
