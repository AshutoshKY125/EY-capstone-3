# Progress

Status values: Not started, In progress, Done (built and tested), Blocked.
A step is marked Done only after its test point has passed.

| Step | Description | Status | Verified by |
|---|---|---|---|
| 1.1 | Plan, layout, synthetic data | Done | Seed files generated; Appendix A layout |
| 1.2 | Shared library and template | Done | 12 unit tests |
| 1.3 | Identity and gateway | Done | Test point A |
| 1.4 | Patient, Doctor and Staff, Appointment | Done | Test point A: 8 tests, T1 and T2 |
| 1.5 | EMR, Lab, Pharmacy | Done | Scenarios 2 and 3 |
| 1.6 | Billing, Bed and Ward, Notification | Done | Scenario 4 |
| 1.7 | Event integration and saga | Done | T3, T5, duplicate-event and cancellation tests |
| 1.8 | React UI | Done | Every page opened for all nine roles; booking done in the browser |
| 1.9 | Containers, contract tests, local scenarios | Done | 39 unit, 23 end-to-end, contract check |
| 2.1 | Azure foundation | Done | 20+ resources; Service Bus and API Management blocked by provider registration |
| 2.2 | MCP, RAG, guardrails, memory | Done | 50 passages, MCP tools, 10 guardrail unit tests |
| 2.3 | Seven agents | Done | 16 agent tests with the real model |
| 2.4 | Orchestrator, A2A, approvals, Foundry agent | Done | Approval pause and resume; Foundry agent tested on Azure |
| 2.5 | Chat and approvals UI | Done | Screenshots in Evidence |
| 2.6 | Azure deployment and CI/CD | In progress | Deployed by script, 37 tests pass on Azure; pipeline deploy stages not run |
| 2.7 | Monitoring instrumentation (stack not decided) | In progress | Local stack complete; Azure export not connected |
| 3.1 | Dashboards and queries | Done | Every panel query checked |
| 3.2 | Alerts, SLOs, runbook, drills | Done | docs/INCIDENT_REPORT.md |
| 3.3 | Test and evaluation report | In progress | docs/TEST_REPORT.md lists the gaps |
| 3.4 | Documentation | Done | README, design note, HOW_TO_TEST |
| 3.5 | Evidence, zip, GitHub | Done | Evidence, zip, GitHub |

## Log

- 2026-12-17: Guide reviewed, plan split into three chunks, tooling checked.
- 2026-12-17: Monitoring stack left open (Prometheus and Grafana likely). Existing Foundry resource will be reused.
- 2026-12-17: Chunk 1 complete. 39 unit and 23 end-to-end tests pass; contracts and lint clean.
- 2026-12-17: Fixed: nginx kept the gateway's old address after a restart. It now looks the name up again.
- 2026-12-17: Not covered in Chunk 1: exported traces and metrics (monitoring stack not decided), backlog board, branch protection.
- 2026-12-17: Chunks 2 and 3 delivered by 17:15 IST. Monitoring stack decided: Grafana, Prometheus, Loki, Tempo. Open items are listed in docs/TEST_REPORT.md.
