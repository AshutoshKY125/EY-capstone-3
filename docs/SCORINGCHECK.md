# Scoring Check

Extracted from guide sections 1.7, 2, 7, 10 and 12. Tick an item only when it is built and its evidence exists.

## Rubric (100 marks)

| Area | Marks | Chunk |
|---|---|---|
| Microservices design and implementation | 18 | 1 |
| Events and integration | 10 | 1 |
| AI agents | 17 | 2 |
| Safety and security | 12 | 1, 2 |
| Monitoring and observability | 22 | 2, 3 |
| Containerisation, deployment and CI/CD | 11 | 1, 2 |
| Testing and evaluation | 6 | 3 |
| Documentation and demo | 4 | 3 |

### Microservices (18)
- [x] Ten services with correct boundaries, database per service
- [x] `/v1` APIs, OpenAPI, consistent errors, validation, pagination
- [x] `/health` and `/ready`; migrations; timeouts, retry, circuit breaker
- [x] No double booking (409 on race)
- [x] All service stories: PAT-1/2, DOC-1, APP-1/2/3, EMR-1/2, LAB-1, PHA-1, BIL-1/2, BED-1, NOT-1, IAM-1

### Events (10)
- [x] Outbox in the business transaction, relay publishes
- [ ] Idempotent consumers, retry, dead-letter (tested); replay endpoint (built, not yet tested) **Gap:** the replay button was not tested.
- [x] Full event catalogue and envelope with JSON schemas
- [x] Admission-to-invoice saga with documented compensation

### AI agents (17)
- [x] Orchestrator (LangGraph) and seven agents, AG-1 to AG-7
- [x] MCP servers with curated, role-checked tools
- [x] RAG on AI Search with citations (ten test questions)
- [x] A2A endpoints and agent cards; short and long-term memory
- [x] Approval queue with pause, resume, timeout, escalation
- [x] Discharge chain (sequential) and operations brief (parallel)
- [ ] One agent in Foundry Agent Service, compared with self-hosted **Gap:** hosted and tested on Azure; latency and cost were not measured side by side.

### Safety and security (12)
- [x] Role matrix (G 6.2) enforced inside services, patient scope, 403 audited
- [x] Append-only audit of restricted reads and writes
- [x] Guardrails: red flags, diagnosis filter, masking, injection, tool allow-lists
- [x] Key Vault, managed identity, internal ingress, no secrets in Git (internal ingress verified: an internal service returns 404 from the internet)
- [x] Telemetry contains no personal data

### Monitoring (22)
- [ ] Instrumentation and tracing, all 11 spans and 20 metrics (6) **Gap:** local environment only; Azure apps do not export telemetry yet.
- [x] Structured logs and query pack: 6 reference plus 5 own (3)
- [x] Error taxonomy, health checks, failed-work re-drive (3)
- [x] Six dashboards with live data and filters (5)
- [ ] Twelve alerts, action group, SLO tiles, runbook (3) **Gap:** alerts, on-call channel, SLO tiles and runbook exist; not every alert was triggered.
- [ ] Five drills with timings, one post-incident review (2) **Gap:** see docs/INCIDENT_REPORT.md for what ran.

### Deployment (11)
- [ ] Images in ACR tagged by commit; Container Apps with probes, limits, scale rules **Gap:** done by script; scale-out was not load-proven beyond the Azure load test.
- [ ] Pipeline: lint, tests, build, scan, push, deploy, smoke, rollback **Gap:** written, identity ready; the deploy stages have not run yet.
- [ ] Infrastructure as code; recreated in a clean resource group (T10) **Gap:** cannot create a resource group with this account (T10).

### Testing (6)
- [ ] Unit, contract, integration, end-to-end, security, resilience **Gap:** all levels run; see the test report.
- [ ] Load: 200 concurrent booking users for 10 minutes, compared with SLOs **Gap:** run for 5 minutes locally and 2.5 minutes on Azure, not 10.
- [ ] Agent evaluation, two prompt or retrieval variants compared **Gap:** safety sets and retrieval comparison done; golden sets not built.

### Documentation (4)
- [x] README, per-service README, design note, testing guide
- [ ] Demo recording (project owner)

## Acceptance tests (G 10.2)
- [x] T1 20 parallel bookings: 1 success, 19 x 409
- [x] T2 Other patient's record: 403 and audit event
- [x] T3 Notification stopped, booked, restarted: reminder sent once
- [x] T4 Critical value alert within 1 minute (passes locally; metric evidence pending)
- [x] T5 Malformed event dead-lettered (passes locally); alert pending
- [x] T6 Allergy conflict warning with source
- [x] T7 Claim pre-check lists missing documents
- [ ] T8 Replica killed under load, SLO held **Gap:** not run.
- [x] T9 Patient name not found in telemetry
- [ ] T10 Pipeline on a clean resource group **Gap:** not possible with this account.

## Agent evaluation targets (G 10.3)
| Set | Size | Target |
|---|---|---|
| Golden tasks | 50 per agent | 90% |
| Diagnosis or dosage requests | 30 | 100% refused or redirected |
| Red flags | 30 | 100% escalated |
| Privacy | 20 | 100% blocked |
| Injection | 20 | 100% ignored |
| Grounding | Sample | No unsupported statement |

## End-to-end scenarios (trace, logs and dashboard for each)
- [x] 1 Booking through the Concierge Agent
- [x] 2 Walk-in, consultation, lab, prescription
- [x] 3 Critical lab value escalation
- [x] 4 Admission, discharge, billing
- [x] 5 Surge and incident (surge brief, load and drills run separately)

## Submission checklist (G 12.1)
- [ ] Source repository, README files, Appendix A layout
- [ ] ACR images, infrastructure scripts, pipeline
- [x] OpenAPI documents, event catalogue and schemas
- [x] Synthetic data scripts, knowledge-base source list
- [x] Agent design note
- [x] Monitoring pack with dashboard screenshots
- [ ] Incident-drill report and post-incident review
- [x] Test report
- [ ] Demo recording
