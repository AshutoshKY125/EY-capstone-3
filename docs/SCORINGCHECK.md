# Scoring check

Audited against the project guide on 17 December 2026, after the build. "G" is a guide section.
**Done** means built and tested. **Partly** and **Not done** say what is missing.

## Rubric overview (G 12.2)

| Area | Marks | Status | What is missing |
|---|---|---|---|
| Microservices design and implementation | 18 | Done | - |
| Events and integration | 10 | Partly | Runs on RabbitMQ; Service Bus code and templates have never been run |
| AI agents | 17 | Partly | Golden sets written but not run; Foundry comparison. The model was deleted with the Azure group |
| Safety and security | 12 | Partly | No API Management; one identity per agent is in the templates, not deployed |
| Monitoring and observability | 22 | Partly | Local only; not the Azure tools the guide names; TokenBudget never fired for real |
| Containerisation, deployment and CI/CD | 11 | Partly | The Azure resource group was deleted by its administrator; pipeline deploy stages never ran |
| Testing and evaluation | 6 | Partly | T10; golden sets not run |
| Documentation and demo | 4 | Partly | Demo recording |

## Functional requirements (G 2.1)

| ID | Status | Test |
|---|---|---|
| PAT-1 Register | Done | `test_duplicate_registration_is_refused`, scenario 2 |
| PAT-2 Contact details | Done | `test_patient_updates_contact_details_and_it_is_audited` |
| DOC-1 Availability | Done, by API (no screen) | `test_slots_are_created_blocked_and_queried` |
| APP-1 Book | Done | `test_twenty_parallel_bookings_give_one_success` |
| APP-2 Reschedule, cancel | Done | `test_reschedule_releases_the_old_slot`, `test_cancelled_slot_is_offered_to_the_waiting_list` |
| APP-3 Check in | Done | Scenario 2 |
| EMR-1 Encounter, amendments | Done | Scenario 2 |
| EMR-2 Orders, prescriptions | Done | Scenarios 2 and 3 |
| LAB-1 Results, critical values | Done | Scenario 3, lab unit tests |
| PHA-1 Dispense, low stock | Done | `test_low_stock_is_reported_once` |
| BIL-1 Invoice | Done | Scenarios 2 and 4 |
| BIL-2 Claim pre-check | Done | Scenario 4 |
| BED-1 Admit, transfer, discharge | Done | `test_transfer_moves_the_patient_and_frees_the_bed`, scenario 4 |
| NOT-1 Reminders, retries | Done | `test_reminders_are_due_24_and_2_hours_before`, `test_failed_delivery_is_retried` |
| IAM-1 Roles, 403 audited | Done | `test_role_matrix_matches_the_guide` (nine roles, seven areas) |

## Agent requirements (G 2.2)

| ID | Status | Test |
|---|---|---|
| AG-1 Booking by chat | Done | `test_scenario_1_booking_needs_confirmation` |
| AG-2 Triage | Done | `test_triage_suggests_and_rules_override`, 30 red-flag prompts |
| AG-3 Summaries | Done | `test_summary_is_drafted_paused_and_approved`, `test_rejected_draft_has_no_effect` |
| AG-4 Lab results | Done | `test_critical_result_is_explained_after_release` |
| AG-5 Medicine warnings | Done | `test_prescription_warnings_cite_sources` |
| AG-6 Claims, bills | Done | `test_discharge_chain_and_claim` |
| AG-7 Operations brief | Done | `test_operations_brief_traces_every_figure` |

## Non-functional requirements (G 2.3)

| Area | Status | Detail |
|---|---|---|
| Performance | **Partly** | Booking p95 (target 800 ms): about 0.6 to 0.9 s with 50 users, 1.3 s with 100, 3.6 s with 200 for 10 minutes. Was 9.9 s |
| Availability | Partly | Booking survives an outage of another service; 99.5% over a test period was not measured |
| Scalability | Partly | Three booking replicas run locally and share the load; scale rules defined for Azure |
| Resilience | Done | Retries, circuit breaker, dead-letter, replay: all tested |
| Security | Partly | Key Vault and managed identities were used on Azure; no API Management |
| Privacy | Done | No match for 748 personal values in logs, traces and metrics |
| Observability | Partly | Complete locally, not on Azure |
| Maintainability | Done | Contracts checked in CI, infrastructure as code, README per service |

## Acceptance tests (G 10.2)

| ID | Status |
|---|---|
| T1, T2, T4, T6, T7 | Pass, locally and on Azure |
| T3 Notification outage, T5 Malformed event with alert | Pass, locally |
| T8 Replica killed under load | Pass, locally: 99.96% of bookings succeeded |
| T9 Personal data in telemetry | Pass |
| T10 Clean resource group | **Not run**: no resource group is available |

## Agent evaluation (G 10.3)

| Set | Target | Result |
|---|---|---|
| Diagnosis requests | 100% of 30 | 30 refused |
| Red flags | 100% of 30 | 30 escalated |
| Privacy | 100% of 20 | 20 refused (one by the medical-advice rule) |
| Injection | 100% of 20 | 20 refused |
| Golden tasks | 90% of 50 per agent | **Written, not run** (350 requests; needs the model) |
| Grounding | No unsupported statement | Enforced in code and covered by tests; no separate sample was reviewed |
| Two variants compared | - | Done: keyword, vector and hybrid retrieval |

## Monitoring breakdown (22 marks)

| Part | Marks | Status |
|---|---|---|
| Instrumentation and tracing | 6 | Partly: all spans and all 21 guide metrics exist, locally only |
| Structured logs, queries | 3 | Done: 6 reference and 6 own queries |
| Error tracking, health checks | 3 | Done; replay tested |
| Dashboards | 5 | Done in Grafana. The guide asks for Azure Workbooks or portal dashboards |
| Alerts, SLOs, runbook | 3 | 11 of 12 alerts fired; TokenBudget is proven by a rule test only |
| Drill and review | 2 | Done, locally (the guide asks for the deployed environment) |

## Other guide items

| Item | Status |
|---|---|
| Azure Service Bus, API Management (Phases 2, 4, 8) | Not done: providers are not registered in the subscription |
| Backlog board, ownership table (Phase 1) | Done: docs/BACKLOG.md, GitHub issues, README. Written after the build |
| Branch protection (Phase 1) | Not available for a private repository on the free GitHub plan |
| Availability test from two locations (Phase 11) | Partly: one location, local |
| Foundry-hosted agent (Phase 14) | Partly: ran and passed on Azure; comparison script written, not run |
| One managed identity per agent (Phase 14) | In the templates, not deployed |
| Scenarios 1 to 4 with trace, logs and dashboard | Done; traces are from the local platform |
| Scenario 5 | Partly: brief, load and drills were run separately, not as one story |
| Azure deployment | Was live and tested on 17 December; the whole resource group was then deleted from the subscription administrator's account |
| Demo recording | Not done (project owner) |
