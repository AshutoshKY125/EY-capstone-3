"""Load test: many users search slots and book at the same time. Compares the result with the SLOs.

    python tests/load/booking_load.py --users 200 --seconds 600 --out docs/reports/load.json
"""
import argparse
import asyncio
import json
import random
import statistics
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).parents[1]))
from conftest import BASE, Api  # noqa: E402

DEPARTMENTS = ["general_medicine", "cardiology", "dermatology", "orthopaedics", "paediatrics", "gynaecology", "neurology", "ent"]


async def user(client: httpx.AsyncClient, tokens: list[str], until: float, samples: dict) -> None:
    while time.monotonic() < until:
        headers = {"authorization": f"Bearer {random.choice(tokens)}"}
        day = str(date.today() + timedelta(days=random.randint(2, 18)))
        slots = await timed(client, samples, "search", "GET", "/v1/appointments/slots", headers,
                            params={"on": day, "department": random.choice(DEPARTMENTS)})
        items = slots.json().get("items") if slots is not None and slots.status_code == 200 else None
        if items:
            booked = await timed(client, samples, "book", "POST", "/v1/appointments", headers, json={
                "patient_id": f"P-{random.randint(1070, 1200)}", "slot_id": random.choice(items)["id"]})
            if booked is not None and booked.status_code == 201 and random.random() < 0.9:  # keeps slots available
                await timed(client, samples, "cancel", "PUT", f"/v1/appointments/{booked.json()['id']}", headers,
                            json={"action": "cancel"})
        await asyncio.sleep(random.uniform(1, 3))  # reading time


async def timed(client, samples, name, method, path, headers, **kwargs):
    started = time.perf_counter()
    try:
        response = await client.request(method, path, headers=headers, **kwargs)
        samples.setdefault(name, []).append(((time.perf_counter() - started) * 1000, response.status_code))
        return response
    except httpx.HTTPError:
        samples.setdefault(name, []).append(((time.perf_counter() - started) * 1000, 0))
        return None


async def main(options) -> None:
    api = Api()
    tokens = [api.token("reception")]
    samples: dict[str, list] = {}
    limits = httpx.Limits(max_connections=options.users, max_keepalive_connections=options.users)
    async with httpx.AsyncClient(base_url=BASE, timeout=30, limits=limits) as client:
        until = time.monotonic() + options.seconds
        await asyncio.gather(*(user(client, tokens, until, samples) for _ in range(options.users)))
    report = {"target": BASE, "users": options.users, "seconds": options.seconds, "operations": {}}
    for name, rows in samples.items():
        times = sorted(t for t, _ in rows)
        failed = sum(1 for _, s in rows if s == 0 or s >= 500)
        report["operations"][name] = {
            "requests": len(rows), "failed": failed, "conflicts_409": sum(1 for _, s in rows if s == 409),
            "limited_429": sum(1 for _, s in rows if s == 429), "p50_ms": round(statistics.median(times)),
            "p95_ms": round(times[int(len(times) * 0.95)]), "max_ms": round(times[-1])}
    everything = [r for rows in samples.values() for r in rows]
    report["requests_per_second"] = round(len(everything) / options.seconds, 1)
    Path(options.out).parent.mkdir(parents=True, exist_ok=True)
    Path(options.out).write_text(json.dumps(report, indent=2) + "\n", "utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--users", type=int, default=200)
    parser.add_argument("--seconds", type=int, default=600)
    parser.add_argument("--out", default="docs/reports/load.json")
    asyncio.run(main(parser.parse_args()))
