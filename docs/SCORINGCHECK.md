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
- [ ] Idempotent consumers, retry, dead-letter (tested); replay endpoint (built, not yet tested)
- [x] Full event catalogue and envelope with JSON schemas
- [x] Admission-to-invoice saga with documented compensation

### AI agents (17)
- [ ] Orchestrator (LangGraph) and seven agents, AG-1 to AG-7
- [ ] MCP servers with curated, role-checked tools
- [ ] RAG on AI Search with citations (ten test questions)
- [ ] A2A endpoints and agent cards; short and long-term memory
- [ ] Approval queue with pause, resume, timeout, escalation
- [ ] Discharge chain (sequential) and operations brief (parallel)
- [ ] One agent in Foundry Agent Service, compared with self-hosted

### Safety and security (12)
- [x] Role matrix (G 6.2) enforced inside services, patient scope, 403 audited
- [x] Append-only audit of restricted reads and writes
- [ ] Guardrails: red flags, diagnosis filter, masking, injection, tool allow-lists
- [ ] Key Vault, managed identity, internal ingress, no secrets in Git
- [ ] Telemetry contains no personal data

### Monitoring (22)
- [ ] Instrumentation and tracing, all 11 spans and 20 metrics (6)
- [ ] Structured logs and query pack: 6 reference plus 5 own (3)
- [ ] Error taxonomy, health checks, failed-work re-drive (3)
- [ ] Six dashboards with live data and filters (5)
- [ ] Twelve alerts, action group, SLO tiles, runbook (3)
- [ ] Five drills with timings, one post-incident review (2)

### Deployment (11)
- [ ] Images in ACR tagged by commit; Container Apps with probes, limits, scale rules
- [ ] Pipeline: lint, tests, build, scan, push, deploy, smoke, rollback
- [ ] Infrastructure as code; recreated in a clean resource group (T10)

### Testing (6)
- [ ] Unit, contract, integration, end-to-end, security, resilience
- [ ] Load: 200 concurrent booking users for 10 minutes, compared with SLOs
- [ ] Agent evaluation, two prompt or retrieval variants compared

### Documentation (4)
- [ ] README, per-service README, design note, testing guide
- [ ] Demo recording (project owner)

## Acceptance tests (G 10.2)
- [x] T1 20 parallel bookings: 1 success, 19 x 409
- [x] T2 Other patient's record: 403 and audit event
- [x] T3 Notification stopped, booked, restarted: reminder sent once
- [ ] T4 Critical value alert within 1 minute (passes locally; metric evidence pending)
- [ ] T5 Malformed event dead-lettered (passes locally); alert pending
- [ ] T6 Allergy conflict warning with source
- [x] T7 Claim pre-check lists missing documents
- [ ] T8 Replica killed under load, SLO held
- [ ] T9 Patient name not found in telemetry
- [ ] T10 Pipeline on a clean resource group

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
- [ ] 1 Booking through the Concierge Agent
- [ ] 2 Walk-in, consultation, lab, prescription
- [ ] 3 Critical lab value escalation
- [ ] 4 Admission, discharge, billing
- [ ] 5 Surge and incident

## Submission checklist (G 12.1)
- [ ] Source repository, README files, Appendix A layout
- [ ] ACR images, infrastructure scripts, pipeline
- [ ] OpenAPI documents, event catalogue and schemas
- [ ] Synthetic data scripts, knowledge-base source list
- [ ] Agent design note
- [ ] Monitoring pack with dashboard screenshots
- [ ] Incident-drill report and post-incident review
- [ ] Test report
- [ ] Demo recording
