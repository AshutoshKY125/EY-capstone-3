# CityCare Smart Hospital Platform

Ten microservices, an API gateway and a React front end. Synthetic data only; not for clinical use.

## Run locally

Needs Docker Desktop and Python 3.11 or later.

```powershell
python -m venv .venv
```
```powershell
.venv\Scripts\python -m pip install cryptography==44.0.3 pytest==8.3.5 httpx==0.28.1
```
```powershell
.venv\Scripts\python scripts/init_env.py
```
```powershell
docker compose up -d --build --wait
```

Open http://127.0.0.1:18090. All demo users share the `DEMO_PASSWORD` value in `.env`:
`patient1` to `patient3`, `doctor1` to `doctor18`, `reception`, `nurse`, `lab`, `pharmacist`, `billing`,
`admin`, `sre`.

## Test

```powershell
.venv\Scripts\python -m pytest tests
```

Lint, unit and contract tests: see the header of `scripts/check.sh`.

Plan and status: [docs/PLAN.md](docs/PLAN.md), [docs/PROGRESS.md](docs/PROGRESS.md).
Events: [events/README.md](events/README.md).
