# Build Plan: Smart Hospital Platform

Source of truth: `Smart Hospital Milestone3_project guide.pdf` (sections referenced as "G x.y").
The guide's 18 phases are delivered in three chunks. Each chunk ends in a working, tested state.

## Chunk 1: Core platform, running locally (no cloud cost)

| Step | Guide phase | Output |
|---|---|---|
| 1.1 | 1 Plan and repository | Appendix A layout, backlog, Definition of Done, seeded synthetic data |
| 1.2 | 3 Template and shared library | `common/`: config, JSON logs, telemetry, errors, JWT, retry, circuit breaker, outbox, idempotent consumer, audit; `create-service` script |
| 1.3 | 4 Identity and gateway | RS256 JWT with JWKS, nine seeded roles, local gateway mirroring the API Management policies |
| 1.4 | 5 Core services | Patient, Doctor and Staff, Appointment (409 on race, waiting list) |
| 1.5 | 6 Clinical services | EMR, Lab, Pharmacy, audit trail |
| 1.6 | 7 Supporting services | Billing (PDF invoice, mock insurer), Bed and Ward, Notification |
| 1.7 | 8 Events | Outbox relay, dead-lettering, traceparent in envelope, admission-to-invoice saga |
| 1.8 | - | React UI with one workspace per role |
| 1.9 | 9 Containers | Dockerfiles, docker-compose, contract tests, scenarios without agents |

Test points: (a) after 1.4, concurrency and access control; (b) after 1.9, full suite and scripted scenarios.

## Chunk 2: AI agents and Azure deployment

| Step | Guide phase | Output |
|---|---|---|
| 2.1 | 2 Azure foundation | Bicep and scripts; every resource is new and named with `ashu` and `capstone3`, except Foundry |
| 2.2 | 12 Agent foundations | MCP servers, AI Search RAG with citations, guardrails, memory, base agent |
| 2.3 | 13 Agents | Seven agents with structured output |
| 2.4 | 14 Orchestration | LangGraph orchestrator, A2A, approval queue, one Foundry-hosted agent |
| 2.5 | - | Chat and approval queue in the UI |
| 2.6 | 10 Deployment and CI/CD | ACR, Container Apps, API Management, Key Vault, GitHub Actions |
| 2.7 | 11 Instrumentation | Traces, metrics and logs sent to the chosen monitoring stack; privacy check |

Test points: (a) after 2.4, agents and guardrails locally; (b) after 2.7, scenarios 1 to 4 on Azure.

## Chunk 3: Operate, verify and submit

| Step | Guide phase | Output |
|---|---|---|
| 3.1 | 15 Dashboards | Six dashboards, query pack, error catalogue, failed-work re-drive |
| 3.2 | 16 Alerts and drill | Twelve alert rules, SLO tiles, runbook, five real drills, post-incident review |
| 3.3 | 17 Testing | Load, security, agent evaluation sets, telemetry privacy search, test report |
| 3.4 | 18 Documentation | README, design note, testing guide, screenshot guide |
| 3.5 | - | Evidence folder, submission zip (no venv, node_modules or local tooling files), GitHub push |

Not included: the demo video, recorded by the project owner.

## Key design decisions

| Decision | Reason |
|---|---|
| Python 3.11 and FastAPI for every service; React front end | G 3.3 names this stack |
| One PostgreSQL server with a separate database and login per service | G 3.3 and 4.4: private data, no cross-service joins |
| Message transport behind one interface: RabbitMQ locally, Service Bus on Azure | G 9 Phase 9 allows a local broker |
| Local gateway applies the same rules as the API Management policies | Same client behaviour in both environments |
| Existing `Foundry-Ashu` resource (gpt-4.1, text-embedding-3-small) is reused | Project owner's decision: only Foundry is reused, all other resources are created new |
| Rules decide emergencies; the model only suggests | G 5.3 design rule |

## Open decision: monitoring stack (needed before step 2.7)

Most likely Prometheus and Grafana; not yet confirmed. Services use only the OpenTelemetry API, so the
choice does not change service code. Until it is made, no exporter or collector is part of the stack.
The guide names Application Insights, Log Analytics and Azure Workbooks (G 3.3, 7.6), and lists Grafana
only as an optional stretch (G 9 Phase 15), so the choice affects how the 22 monitoring marks are argued.

## Definition of Done (per service)

Tests pass; `/health` and `/ready` work; traces, metrics and JSON logs emitted; README and
`openapi.json` present; role and patient-scope checks enforced; no secrets or personal data in logs.
