"""T9: searches logs, traces and metric labels for the personal data of every synthetic patient."""
import json
from pathlib import Path

import httpx

GRAFANA, PROM = "http://127.0.0.1:18093/api/datasources/proxy/uid", "http://127.0.0.1:18092"
ROOT = Path(__file__).parents[1]


def main() -> None:
    patients = json.loads((ROOT / "data/seed/patients.json").read_text("utf-8"))
    secrets = {v for p in patients for v in (p["name"], p["phone"], p["email"], p["insurance_id"]) if v}
    secrets |= {"Test Person", "Synthetic complaint text", "Cough for five days", "upper respiratory", "crushing chest pain"}
    found, size = set(), {"log_lines": 0, "traces": 0, "metric_series": 0}

    end = None
    for _ in range(12):  # newest 60,000 lines, in pages
        query = {"query": '{service_name=~".+"}', "limit": 5000, "since": "6h"} | ({"end": end} if end else {})
        streams = httpx.get(f"{GRAFANA}/loki/loki/api/v1/query_range", params=query, timeout=60).json()["data"]["result"]
        lines = [(int(v[0]), v[1], json.dumps(s["stream"], ensure_ascii=False)) for s in streams for v in s["values"]]
        if not lines:
            break
        size["log_lines"] += len(lines)
        text = "\n".join(a + b for _, a, b in lines)
        found |= {("log", s) for s in secrets if s in text}
        end = str(min(t for t, _, _ in lines))

    traces = httpx.get(f"{GRAFANA}/tempo/api/search", params={"q": "{}", "limit": 300}, timeout=60).json().get("traces") or []
    for t in traces:
        text = httpx.get(f"{GRAFANA}/tempo/api/traces/{t['traceID']}", timeout=60).text
        found |= {("trace", s) for s in secrets if s in text}
    size["traces"] = len(traces)

    series = httpx.get(f"{PROM}/api/v1/series", params={"match[]": '{__name__=~"sh_.*|http_.*|span_.*"}'}, timeout=60).json()["data"]
    size["metric_series"] = len(series)
    text = json.dumps(series, ensure_ascii=False)
    found |= {("metric", s) for s in secrets if s in text}

    report = {"searched_values": len(secrets), **size, "matches": sorted(map(list, found))}
    (ROOT / "docs/reports/telemetry_privacy.json").write_text(json.dumps(report, indent=2) + "\n", "utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
