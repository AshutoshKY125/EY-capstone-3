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
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).parents[1]))
from conftest import BASE, Api  # noqa: E402

BOOKING_DAYS = (20, 100)  # later than the days that tests and demonstrations use
DEPARTMENTS = ["general_medicine", "cardiology", "dermatology", "orthopaedics", "paediatrics", "gynaecology", "neurology", "ent"]


async def user(client: aiohttp.ClientSession, tokens: list[str], until: float, samples: dict) -> None:
    while time.monotonic() < until:
        headers = {"authorization": f"Bearer {random.choice(tokens)}"}
        day = str(date.today() + timedelta(days=random.randint(*BOOKING_DAYS)))
        slots = await timed(client, samples, "search", "GET", "/v1/appointments/slots", headers,
                            params={"on": day, "department": random.choice(DEPARTMENTS)})
        items = slots[1].get("items") if slots and slots[0] == 200 else None
        if items:
            booked = await timed(client, samples, "book", "POST", "/v1/appointments", headers, json={
                "patient_id": f"P-{random.randint(1070, 1200)}", "slot_id": random.choice(items)["id"]})
            if booked and booked[0] == 201 and random.random() < 0.9:  # keeps slots available
                await timed(client, samples, "cancel", "PUT", f"/v1/appointments/{booked[1]['id']}", headers,
                            json={"action": "cancel"})
        await asyncio.sleep(random.uniform(1, 3))  # reading time


async def timed(client, samples, name, method, path, headers, **kwargs):
    """Returns (status, body), or None when there was no answer."""
    started = time.perf_counter()
    try:
        async with client.request(method, BASE + path, headers=headers, **kwargs) as response:
            body = await response.json()
        samples.setdefault(name, []).append((time.time(), (time.perf_counter() - started) * 1000, response.status))
        return response.status, body
    except (aiohttp.ClientError, TimeoutError, ValueError):
        samples.setdefault(name, []).append((time.time(), (time.perf_counter() - started) * 1000, 0))
        return None


async def group(users: int, seconds: int, tokens: list[str]) -> dict[str, list]:
    samples: dict[str, list] = {}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30),
                                     connector=aiohttp.TCPConnector(limit=0)) as client:
        until = time.monotonic() + seconds
        await asyncio.gather(*(user(client, tokens, until, samples) for _ in range(users)))
    return samples


def run_group(users: int, seconds: int, tokens: list[str]) -> dict[str, list]:
    return asyncio.run(group(users, seconds, tokens))


def main(options) -> None:
    # Several processes, so that the generator itself is never the limit that is measured.
    tokens, processes = [Api().token("reception")], max(1, options.users // 50)
    shares = [options.users // processes + (i < options.users % processes) for i in range(processes)]
    samples: dict[str, list] = {}
    with ProcessPoolExecutor(processes) as pool:
        for part in pool.map(run_group, shares, [options.seconds] * processes, [tokens] * processes):
            for name, rows in part.items():
                samples.setdefault(name, []).extend(rows)
    report = {"target": BASE, "users": options.users, "seconds": options.seconds, "operations": {}}
    for name, rows in samples.items():
        times = sorted(t for _, t, _ in rows)
        failed = sum(1 for *_, s in rows if s == 0 or s >= 500)
        report["operations"][name] = {
            "requests": len(rows), "failed": failed, "conflicts_409": sum(1 for *_, s in rows if s == 409),
            "limited_429": sum(1 for *_, s in rows if s == 429), "p50_ms": round(statistics.median(times)),
            "under_800ms_pct": round(100 * sum(t < 800 for t in times) / len(times), 1),
            "p95_ms": round(times[int(len(times) * 0.95)]), "max_ms": round(times[-1])}
    everything = [r for rows in samples.values() for r in rows]
    report["requests_per_second"] = round(len(everything) / options.seconds, 1)
    if options.timeline:  # bookings in 10-second steps, to see the effect of a failure during the run
        start, steps = min(at for at, *_ in everything), {}
        for at, ms, status in samples["book"]:
            steps.setdefault(int((at - start) // 10) * 10, []).append((ms, status))
        report["booking_timeline"] = [
            {"second": k, "requests": len(v), "failed": sum(s == 0 or s >= 500 for _, s in v),
             "p95_ms": round(sorted(ms for ms, _ in v)[int(len(v) * 0.95)])} for k, v in sorted(steps.items())]
    Path(options.out).parent.mkdir(parents=True, exist_ok=True)
    Path(options.out).write_text(json.dumps(report, indent=2) + "\n", "utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--users", type=int, default=200)
    parser.add_argument("--seconds", type=int, default=600)
    parser.add_argument("--out", default="docs/reports/load.json")
    parser.add_argument("--timeline", action="store_true")
    main(parser.parse_args())
