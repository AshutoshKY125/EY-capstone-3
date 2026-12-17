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
| 2.1 | Azure foundation | Not started | |
| 2.2 | MCP, RAG, guardrails, memory | Not started | |
| 2.3 | Seven agents | Not started | |
| 2.4 | Orchestrator, A2A, approvals, Foundry agent | Not started | |
| 2.5 | Chat and approvals UI | Not started | |
| 2.6 | Azure deployment and CI/CD | Not started | |
| 2.7 | Monitoring instrumentation (stack not decided) | Not started | |
| 3.1 | Dashboards and queries | Not started | |
| 3.2 | Alerts, SLOs, runbook, drills | Not started | |
| 3.3 | Test and evaluation report | Not started | |
| 3.4 | Documentation | Not started | |
| 3.5 | Evidence, zip, GitHub | Not started | |

## Log

- 2026-12-17: Guide reviewed, plan split into three chunks, tooling checked.
- 2026-12-17: Monitoring stack left open (Prometheus and Grafana likely). Existing Foundry resource will be reused.
- 2026-12-17: Chunk 1 complete. 39 unit and 23 end-to-end tests pass; contracts and lint clean.
- 2026-12-17: Fixed: nginx kept the gateway's old address after a restart. It now looks the name up again.
- 2026-12-17: Not covered in Chunk 1: exported traces and metrics (monitoring stack not decided), backlog board, branch protection.
