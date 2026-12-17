# Progress

Status values: Not started, In progress, Done (built and tested), Blocked.
A step is marked Done only after its test point has passed.

| Step | Description | Status | Verified by |
|---|---|---|---|
| 1.1 | Plan, layout, synthetic data | Done | Seed files generated; Appendix A layout |
| 1.2 | Shared library and template | Done | 12 unit tests |
| 1.3 | Identity and gateway | Done | Role matrix now tested for nine roles and seven areas |
| 1.4 | Patient, Doctor and Staff, Appointment | Done | Test point A: 8 tests, T1 and T2 |
| 1.5 | EMR, Lab, Pharmacy | Done | Scenarios 2 and 3 |
| 1.6 | Billing, Bed and Ward, Notification | Done | Scenario 4; transfer, reminder and retry tests |
| 1.7 | Event integration and saga | Done | T3, T5, duplicate, cancellation and replay tests |
| 1.8 | React UI | Done | Every page opened for all nine roles; booking done in the browser |
| 1.9 | Containers, contract tests, local scenarios | Done | 49 unit tests, contract check, 65 end-to-end tests |
| 2.1 | Azure foundation | Done | Deployed on 17 December; apps and registry deleted later from the administrator's account |
| 2.2 | MCP, RAG, guardrails, memory | Done | 50 passages, MCP tools, 10 guardrail unit tests |
| 2.3 | Seven agents | Done | 16 agent tests with the real model |
| 2.4 | Orchestrator, A2A, approvals, Foundry agent | Done | Approval pause and resume; Foundry agent tested on Azure |
| 2.5 | Chat and approvals UI | Done | Screenshots in Evidence |
| 2.6 | Azure deployment and CI/CD | Done | Pipeline run: test, scan, build, migrate, deploy, smoke test |
| 2.7 | Monitoring instrumentation (Grafana stack) | Done | Telemetry of every app in Application Insights |
| 3.1 | Dashboards and queries | Done | Six dashboards, every query checked |
| 3.2 | Alerts, SLOs, runbook, drills | Done | 11 of 12 alerts fired, five drills |
| 3.3 | Test and evaluation report | Done | Golden sets, load test, T8 and T10 done |
| 3.4 | Documentation | Done | README, design note, HOW_TO_TEST |
| 3.5 | Evidence, zip, GitHub | Done | Evidence, zip, GitHub |

## Log

- 2026-12-17: Guide reviewed, plan split into three chunks, tooling checked.
- 2026-12-17: Monitoring stack left open (Prometheus and Grafana likely). Existing Foundry resource will be reused.
- 2026-12-17: Chunk 1 complete. 39 unit and 23 end-to-end tests pass; contracts and lint clean.
- 2026-12-17: Fixed: nginx kept the gateway's old address after a restart. It now looks the name up again.
- 2026-12-17: Not covered in Chunk 1: exported traces and metrics (monitoring stack not decided), backlog board, branch protection.
- 2026-12-17: Chunks 2 and 3 delivered by 17:15 IST. Monitoring stack decided: Grafana, Prometheus, Loki, Tempo. Open items are listed in docs/TEST_REPORT.md.
- 2026-12-17, audit against the guide. Found and fixed:
  - Three permissions differed from the guide's role table (receptionist billing and beds, nurse pharmacy).
  - The two Sev 1 alerts, ServiceDown and CriticalLabAlertLate, could not fire. Both now proven by test.
  - Creating slots twice reported -1; the SRE saw patient ids in message lists.
  - The assistant gave up when several days were full; it now moves on to the next free day.
  - Added 26 tests for requirements that were built but untested.
- 2026-12-17, from 18:35 IST: the subscription administrator's account deleted this project's Azure apps, jobs and image registry. The database, Key Vault, AI Search and storage still existed at 18:55 IST. Nothing was redeployed. `infra/` can recreate them.
- Repository renamed to EY-capstone-3.
- 2026-12-17, evening: the administrator deleted the whole Azure resource group, including the model and the search index. Agents cannot run until a new group exists.
- Booking bottleneck found and fixed: 200 users p95 9.9 s to 3.6 s, 40 to 89 requests a second. 10-minute run, T8 and DatabasePressure done.
- Added: golden sets and runner, alert rule tests, backlog, ownership table, dashboard panels for replicas, revision and failed calls, a trace per drill.
- Azure templates now create their own model account, Log Analytics, Application Insights and one identity per agent. They compile; they have not been deployed.
- All Grafana screenshots retaken with the Grafana header visible.
- Defect found and fixed: after heavy load a critical lab alert waited up to 603 s behind booking messages. Urgent messages now go first (0.33 s with 11,000 waiting).
- 2026-12-17, 22:50 IST: the resource group was empty and available again. Everything was rebuilt from the scripts with its own model account, Log Analytics, Application Insights and an identity per agent.
- 2026-12-18: first complete pipeline run. Its image scan stopped the release until nginx, PyJWT and langchain-core were upgraded.
- Golden sets run (92% to 100%), hosting comparison done, six workbooks, twelve alert rules and availability tests from three locations on Azure.
- Privacy defect found on Azure and fixed: a database error message put patient details into a trace. Error texts no longer leave the services.
