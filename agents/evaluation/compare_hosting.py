"""Compares the bill explanation hosted in this platform and in Foundry Agent Service (guide, Phase 14 step 4).

    GATEWAY_URL=... DEMO_PASSWORD=... python agents/evaluation/compare_hosting.py
"""
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from conftest import Api  # noqa: E402

RUNS = 8
PRICE_IN, PRICE_OUT = 2 / 1e6, 8 / 1e6  # USD per token, gpt-4.1 list price used on dashboard 5


def main() -> None:
    api = Api()
    billing, report = api("billing"), {}
    invoice = next(i for i in billing.get("/v1/invoices", params={"size": 50}).json()["items"] if i["type"] == "ipd")
    for host in ("self", "foundry"):
        times, amounts_ok = [], 0
        for _ in range(RUNS):
            started = time.perf_counter()
            r = billing.post("/v1/agent-tasks", json={"task": "explain_bill", "refs": {"invoice_id": invoice["id"], "host": host}}, timeout=120)
            if r.status_code == 200:
                times.append(time.perf_counter() - started)
                amounts_ok += f"{invoice['total']:g}" in r.json()["reply"].replace(",", "")
        rows = [x for x in api("admin").get("/v1/agent-tasks/runs", params={"size": RUNS}).json()["items"] if x["intent"] == "explain_bill"]
        tokens_in, tokens_out = (statistics.mean(x[k] for x in rows) for k in ("tokens_in", "tokens_out"))
        report[host] = {"runs": RUNS, "succeeded": len(times), "correct_total": amounts_ok, "median_s": round(statistics.median(times), 1),
                        "slowest_s": round(max(times), 1), "tokens_in": round(tokens_in), "tokens_out": round(tokens_out),
                        "usd_per_1000": round(1000 * (tokens_in * PRICE_IN + tokens_out * PRICE_OUT), 2)}
    (ROOT / "docs/reports/hosting.json").write_text(json.dumps(report, indent=2) + "\n", "utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
