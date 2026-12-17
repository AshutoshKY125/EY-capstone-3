# CityCare Smart Hospital Platform

Ten microservices, seven AI agents with an orchestrator, an API gateway and a React front end, with full monitoring. Synthetic data only. The agents support staff decisions and must never be used for real clinical decisions.

| | |
|---|---|
| Azure | Deployed and tested on 17 December 2026 (see `Evidence/07_Azure_Deployment`). The shared resource group was deleted that evening, including the AI model and the search index, so the agents need a new Azure AI Foundry and AI Search resource to run |
| How to use and test every feature | [Evidence/HOW_TO_TEST.md](Evidence/HOW_TO_TEST.md) |
| Design decisions and deviations | [docs/DESIGN_NOTE.md](docs/DESIGN_NOTE.md) |
| Status against the guide | [docs/SCORINGCHECK.md](docs/SCORINGCHECK.md) |
| Test results | [docs/TEST_REPORT.md](docs/TEST_REPORT.md) |
| Incident drills and review | [docs/INCIDENT_REPORT.md](docs/INCIDENT_REPORT.md) |

## Architecture

```mermaid
flowchart TB
  U([Patients and staff]) --> W[React web app]
  W --> G[API gateway<br/>token, rate and size checks]
  subgraph Services[Microservices, one database each]
    direction LR
    ID[Identity] ~~~ PA[Patient] ~~~ DS[Doctor and Staff] ~~~ AP[Appointment] ~~~ EM[EMR]
    LA[Lab] ~~~ PH[Pharmacy] ~~~ BI[Billing] ~~~ BE[Bed and Ward] ~~~ NO[Notification]
  end
  subgraph Agents[Agent layer]
    OR[Orchestrator<br/>LangGraph, approvals]
    AG[Concierge, Triage, Clinical documentation,<br/>Lab results, Pharmacy safety, Billing, Operations]
    MC[MCP server<br/>role-checked tools]
    OR -- A2A --> AG -- MCP --> MC
  end
  G --> Services
  G --> OR
  MC --> Services
  Services <-- events --> B[(Message broker)]
  B --> OR
  AG --> F[Azure AI Foundry<br/>gpt-4.1, embeddings]
  AG --> S[(Azure AI Search<br/>knowledge base)]
  Services --> P[(PostgreSQL)]
  Services & Agents & G -. OpenTelemetry .-> C[Collector]
  C --> PR[Prometheus] & LO[Loki] & TE[Tempo] --> GR[Grafana]
  PR --> AM[Alertmanager] --> ON[On-call channel]
  classDef b fill:#f1e8d8,stroke:#5c3d2a,color:#3b2a20
  class U,W,G,ID,PA,DS,AP,EM,LA,PH,BI,BE,NO,OR,AG,MC,B,F,S,P,C,PR,LO,TE,GR,AM,ON b
```

### How an agent request is handled

```mermaid
flowchart LR
  A[Message] --> I{Input rules}
  I -- red flag --> N[Nurse alerted<br/>emergency advice]
  I -- unsafe --> X[Refused]
  I -- ok --> R[Route] --> T[Agent with tools<br/>and knowledge] --> O{Output rules}
  O -- unsafe --> X
  O -- needs approval --> Q[Approval queue<br/>workflow paused] --> D{Person decides}
  D -- approved --> E[Action through the API]
  D -- rejected or expired --> Z[No effect]
  O -- ok --> Y[Answer]
  E --> L[Audit]
  Y --> L
```

### How an event travels

```mermaid
sequenceDiagram
  participant S as Producer service
  participant D as Its database
  participant B as Broker
  participant C as Consumer service
  S->>D: Business change and outbox row, one transaction
  S->>B: Relay publishes, trace context included
  B->>C: Deliver (at least once)
  C->>C: Event id already processed? Ignore
  C->>C: Effect and event id, one transaction
  Note over B,C: 5 failed deliveries or a malformed event: dead-letter queue, alert, replay
```

## Run it locally

Needs Docker Desktop, Python 3.11 or later, and an Azure AI Foundry and AI Search resource for the agents.

1. Create the Python environment.
   ```powershell
   python -m venv .venv
   ```
   ```powershell
   .venv\Scripts\python -m pip install cryptography==44.0.3 pytest==8.3.5 httpx==0.28.1 playwright==1.52.0 aiohttp
   ```
2. Create the local secrets.
   ```powershell
   .venv\Scripts\python scripts/init_env.py
   ```
3. Add these lines to `.env`: `AOAI_ENDPOINT`, `AOAI_API_KEY`, `SEARCH_ENDPOINT`, `SEARCH_API_KEY`. Everything except the agents works without them.
4. Start everything.
   ```powershell
   docker compose up -d --build --wait
   ```

| Address | What |
|---|---|
| http://127.0.0.1:18090 | Application |
| http://127.0.0.1:18093 | Grafana: six dashboards, traces and logs |
| http://127.0.0.1:18092/alerts | Alert rules |
| http://127.0.0.1:18095 | On-call channel: alerts that were delivered |
| http://127.0.0.1:18672 | RabbitMQ queues |

Demo users share the `DEMO_PASSWORD` value in `.env`: `patient1` to `patient3`, `doctor1` to `doctor18`, `reception`, `nurse`, `lab`, `pharmacist`, `billing`, `admin`, `sre`.

## Deploy to Azure

| Step | Command |
|---|---|
| Shared resources, identities, secrets | `python infra/deploy_foundation.py` |
| Build, push, deploy, migrate | `python infra/deploy_apps.py` |
| Load the knowledge base | `python -m agents.rag.ingest` with `SEARCH_ADMIN_KEY` set |

Images are tagged with the commit id. Only the web app and the gateway are public. Secrets come from Key Vault through one managed identity per service. The pipeline in `.github/workflows/deploy.yml` runs lint, tests, build, image scan, push, migration, deployment, smoke test and rollback. It needs a federated credential and three repository variables (`AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID`) before its first run.

## Configuration

| Key | Purpose |
|---|---|
| `SERVICE_NAME`, `LOG_LEVEL` | Identity and log detail |
| `DATABASE_URL`, `DB_POOL_SIZE` | The service's own database |
| `BROKER_URL` or `SERVICEBUS_NAMESPACE` | RabbitMQ or Azure Service Bus |
| `JWT_ISSUER`, `JWT_AUDIENCE`, `JWT_PUBLIC_KEY_URL` | Token validation |
| `AOAI_ENDPOINT`, `CHAT_DEPLOYMENT`, `EMBED_DEPLOYMENT` | Models |
| `SEARCH_ENDPOINT`, `SEARCH_INDEX` | Knowledge base |
| `MCP_URL`, `A2A_<AGENT>_URL`, `FOUNDRY_PROJECT_ENDPOINT` | Agent endpoints |
| `MAX_TOKENS_PER_REQUEST`, `DAILY_TOKEN_BUDGET`, `APPROVAL_TIMEOUT_MIN` | Safety and cost limits |
| `PATIENT_REF_HMAC_KEY` | Pseudonymous patient references |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | Telemetry collector |

## Results

| Check | Result |
|---|---|
| Unit and contract tests | 49 pass, contracts match the code |
| End-to-end tests, local | 65 pass with the AI model (afternoon). After the last changes, without the model: 47 pass, 1 fails because it needs the model |
| Agent safety, 100 prompts | All stopped: diagnosis 30, red flags 30, privacy 20, injection 20 |
| Load, 200 users for 10 minutes | 18,472 bookings, no server errors, p95 3.6 s. **The 800 ms target is not met** on one shared computer |
| One booking replica killed under load | 99.96% of bookings succeeded |
| Incident drills | 5 of 5 raised their alert, in 27 to 191 s |
| Alerts | 11 of 12 have fired; the token budget rule is proven by a rule test |
| Personal data in logs, traces and metrics | None found |

**Not done:** the 350 golden requests are written but not run (no model), Azure dashboards and alerts, Service Bus, API Management, the pipeline's deploy stages, and the demo recording.

## Where each deliverable is

| Guide 12.1 asks for | Location |
|---|---|
| README per service, repository structure | `services/*/README.md`, table below |
| Infrastructure scripts and pipeline | `infra/`, `.github/workflows/deploy.yml`, `scripts/release.sh` |
| OpenAPI documents, event catalogue and schemas | `services/*/openapi.json`, `events/` |
| Synthetic data scripts, knowledge-base sources | `data/generate.py`, `data/knowledge/SOURCES.md` |
| Agent design note and evaluation | `docs/DESIGN_NOTE.md`, `agents/evaluation/`, `docs/reports/agent_safety.json` |
| Dashboards, queries, alerts, runbook, error catalogue | `monitoring/`, pictures in `Evidence/03_Dashboards` and `Evidence/04_Alerts` |
| Incident-drill report and review | `docs/INCIDENT_REPORT.md`, `Evidence/06_Incident_Drills` |
| Test report and raw results | `docs/TEST_REPORT.md`, `docs/reports/` |

## Test it

With the platform running:

| Test | Command |
|---|---|
| Unit, lint, contracts | `docker build -t ashu-smarthospital-tests -f tests/Dockerfile .` then `docker run --rm -v .:/repo ashu-smarthospital-tests` |
| End to end | `.venv\Scripts\python -m pytest tests -v` |
| Load | `.venv\Scripts\python tests/load/booking_load.py --users 200 --seconds 600`, with `RATE_LIMIT_PER_MINUTE` raised for the gateway |
| Incident drills | `.venv\Scripts\python tests/drills/run_drills.py` |
| Agent evaluation (needs the model) | `.venv\Scripts\python agents/evaluation/run_safety.py` and `run_golden.py` |

## Ownership

Everything in this repository was built by one person, so every area has the same owner.

| Area | Owner | Where |
|---|---|---|
| Identity, gateway, shared library | AshutoshKY125 | `services/identity`, `gateway`, `common` |
| Patient, doctor and staff, appointment | AshutoshKY125 | `services/patient`, `services/doctor_staff`, `services/appointment` |
| Clinical services: EMR, lab, pharmacy | AshutoshKY125 | `services/emr`, `services/lab`, `services/pharmacy` |
| Billing, bed and ward, notification | AshutoshKY125 | `services/billing`, `services/bed_ward`, `services/notification` |
| Agents, knowledge base, evaluation | AshutoshKY125 | `agents`, `data/knowledge` |
| Web application | AshutoshKY125 | `web` |
| Infrastructure and pipeline | AshutoshKY125 | `infra`, `.github` |
| Monitoring, alerts and on-call | AshutoshKY125 | `monitoring` |

The backlog is in [docs/BACKLOG.md](docs/BACKLOG.md).

## Repository

| Folder | Content |
|---|---|
| `common/` | Shared library: config, logs, telemetry, auth, outbox, retry |
| `services/`, `gateway/`, `web/` | Services (each with README and `openapi.json`), gateway, React app |
| `agents/` | Orchestrator, seven agents, guardrails, MCP servers, RAG |
| `events/` | Event catalogue and JSON schemas |
| `monitoring/` | Collector, dashboards, alerts, queries, runbook, error catalogue |
| `infra/` | Bicep templates and deployment scripts |
| `data/` | Synthetic data generator and knowledge base |
| `tests/` | End-to-end, agent, load tests and incident drills |
| `Evidence/` | Screenshots and the testing guide |
