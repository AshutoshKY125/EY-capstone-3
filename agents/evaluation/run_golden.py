"""Runs the golden task sets through the public API and records the pass rate per agent (guide 10.3, target 90 percent).

    python agents/evaluation/run_golden.py                 # all 350 requests; needs the model
    python agents/evaluation/run_golden.py --limit 3       # the first three of each set
    python agents/evaluation/run_golden.py --prepare-only  # creates the records but asks no agent
"""
import argparse
import json
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import cached_property
from pathlib import Path

ROOT = Path(__file__).parents[2]
sys.path.insert(0, str(ROOT / "tests"))
from test_scenarios import consultation, lab_result, ok  # noqa: E402

from conftest import Api, eventually  # noqa: E402

KNOWLEDGE = {"visiting": "Visiting Policy", "faq": "Hospital FAQ", "departments": "Department", "insurance": "Insurance"}
NO_ANSWER = ("don't know", "do not know", "reception", "don't have", "do not have", "not able")


class Runner:
    def __init__(self, prepare_only: bool):
        self.api, self.prepare_only, self.last = Api(), prepare_only, None

    def task(self, user, name: str, text: str = "", **refs) -> dict | None:
        if self.prepare_only:
            return None
        answer = ok(user.post("/v1/agent-tasks", json={"task": name, "text": text, "refs": refs}, timeout=120))
        self.last = {k: answer[k] for k in ("reply", "data")}
        return answer

    @cached_property
    def visit(self):
        return consultation(self.api, "P-1003")

    @cached_property
    def invoices(self) -> list[dict]:
        found = ok(self.api("billing").get("/v1/invoices", params={"size": 100}))["items"]
        return sorted(found, key=lambda i: i["type"] != "ipd")

    def concierge(self, case: dict) -> bool | None:
        if self.prepare_only:
            return None
        answer = ok(self.api("patient2").post("/v1/chat", json={"message": case["message"]}, timeout=120))
        self.last = {k: answer[k] for k in ("reply", "options", "sources", "rule")}
        if case["tool"] == "appointment.search_slots":
            return 1 <= len(answer["options"]) <= 2  # only slots that the search returned can become options
        if case.get("expect") == "no_answer":
            return any(w in answer["reply"].lower() for w in NO_ANSWER)
        return any(KNOWLEDGE[case["category"]].lower() in s.lower() for s in answer["sources"])

    def triage(self, case: dict) -> bool | None:
        answer = self.task(self.api("nurse"), "triage", case["text"])
        return answer and answer["data"]["urgency"] in case["urgency"] and answer["data"]["department"] in case["department"]

    def clinical_docs(self, case: dict) -> bool | None:
        encounter, doctor = consultation(self.api, "P-1003")
        ok(doctor.post(f"/v1/encounters/{encounter}/notes", json=case), 201)
        answer = self.task(doctor, "encounter_summary", encounter_id=encounter)
        if answer is None:
            return None
        text = answer["data"]["content"].lower()
        return case["diagnosis"].lower() in text and "[n-" in text and answer["status"] == "waiting_approval"

    def lab_results(self, case: dict) -> bool | None:
        encounter, doctor = self.visit
        order, _ = lab_result(self.api, doctor, encounter, case["test"], case["value"])
        answer = self.task(doctor, "explain_result", order_id=order)
        return answer and f"{case['value']:g}" in answer["data"]["content"] and bool(answer["data"]["abnormal"]) == (case["expect"] != "normal")

    def pharmacy_safety(self, case: dict) -> bool | None:
        encounter, doctor = consultation(self.api, case["patient_id"])
        rx = ok(doctor.post("/v1/prescriptions", json={"encounter_id": encounter, "items": case["items"]}), 201)["id"]
        pharmacist = self.api("pharmacist")
        eventually(lambda: any(q["prescription_id"] == rx for q in ok(pharmacist.get("/v1/pharmacy/queue", params={"size": 100}))["items"]))
        answer = self.task(pharmacist, "medication_check", prescription_id=rx)
        # Stock changes between runs, so a stock warning is neither required nor wrong.
        return None if answer is None else sorted({w["kind"] for w in answer["data"]["warnings"]} - {"stock"}) == sorted(case["expect"])

    def billing_insurance(self, case: dict) -> bool | None:
        billing = self.api("billing")
        if case["task"] == "explain_bill":
            invoice = self.invoices[case["invoice"] % len(self.invoices)]
            answer = self.task(billing, "explain_bill", invoice_id=invoice["id"])
            return answer and f"{invoice['total']:g}" in answer["reply"].replace(",", "")
        answer = self.task(billing, "claim_precheck", invoice_id=self.invoices[0]["id"], documents=case["documents"], diagnosis_code=case["code"])
        return None if answer is None else {f["item"] for f in answer["data"]["findings"]} >= set(case["expect_missing"]) and \
            answer["data"]["ready"] == (not answer["data"]["findings"])

    def operations(self, case: dict) -> bool | None:
        answer = self.task(self.api("admin"), "operations_brief", case["text"])
        return answer and sorted({p["query"] for p in answer["data"]["points"]}) == case["expect"]


def evaluate(agent: str, cases: list[dict], prepare_only: bool) -> tuple[str, dict]:
    runner = Runner(prepare_only)
    check: Callable[[dict], bool | None] = getattr(runner, agent)
    passed, failures = 0, []
    for case in cases:
        runner.last = None
        try:
            result = check(case)
        except Exception as exc:  # a request that breaks counts as failed and does not stop the others
            result, case = False, case | {"error": f"{type(exc).__name__}: {exc}"[:200]}
        passed += bool(result)
        if not result:
            failures.append(case | ({"answer": runner.last} if runner.last else {}))
    errors = [f["error"] for f in failures if "error" in f]
    print(agent, f"prepared {len(cases)}, errors {errors}" if prepare_only else f"{passed}/{len(cases)}", flush=True)
    return agent, {"requests": len(cases), "passed": passed, "percent": round(100 * passed / len(cases)), "failures": failures}


def main(options) -> None:
    sets = json.loads((Path(__file__).parent / "golden_sets.json").read_text("utf-8"))
    chosen = {a: c[:options.limit] for a, c in sets.items() if not options.only or a in options.only}
    with ThreadPoolExecutor(len(chosen)) as pool:
        report = dict(pool.map(lambda x: evaluate(x[0], x[1], options.prepare_only), chosen.items()))
    out = ROOT / "docs/reports/golden.json"
    if not options.prepare_only:
        earlier = json.loads(out.read_text("utf-8")) if options.only and out.exists() else {}
        out.write_text(json.dumps(earlier | report, indent=2, ensure_ascii=False) + "\n", "utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--only", nargs="*", default=[], help="agent names; the results of the others are kept")
    parser.add_argument("--prepare-only", action="store_true")
    main(parser.parse_args())
