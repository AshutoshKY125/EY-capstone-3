# Screenshot guide

## Already in this folder

Every picture is one laptop screen, 1440 x 900. A page longer than that is split into `_Part_1`, `_Part_2` and so on.

| Folder | Content |
|---|---|
| `01_Application` | Sign-in, assistant, red flag, nurse task, platform status, audit trail |
| `02_Scenarios` | Scenarios 1 to 5 |
| `03_Dashboards` | All six dashboards with live data |
| `04_Alerts` | Alert rules, Alertmanager, metric targets, broker queues with dead letters, and alerts received by the on-call channel |
| `05_Traces_and_Logs` | A booking traced from the gateway to the services, an event with its consumers in one trace, and logs of one flow by correlation id |
| `06_Incident_Drills` | Alert, dashboard and trace for each of the five drills (guide 7.11), and the killed replica (T8) |
| `07_Azure_Deployment` | The app running on Azure on 17 December before the resource group was deleted, and the resource list. The browser address is not in the pictures |
| `08_Tests` | One database per service |
| `09_Security_and_Agents` | Blocked injection and privacy requests, agent cards (A2A) and MCP tools |

## How the pictures answer the guide

| Guide asks for | Files |
|---|---|
| Six dashboards with live data (7.6, 12.1) | `03_Dashboards`, taken in Grafana. Dashboards 3 to 6 show 16:40 to 17:15 on 17 December, when the agents could still run |
| Alert, dashboard and trace per drill (7.11) | `06_Incident_Drills/Drill_1` to `Drill_5` |
| Application map (Phase 15) | `Dashboard_2`, panel "Service map" |
| End-to-end transaction (Phase 15) | `05_Traces_and_Logs` |
| Restart visible on a dashboard (T8) | `T8_Replica_Restart_Dashboard_Part_2`, panel "Restarts" |
| Live Metrics (Phase 15) | Not available: it is an Application Insights screen |

## To take by hand

Use the browser at full screen and 100% zoom, and capture only the visible screen.

| # | File name | Where | What must be visible |
|---|---|---|---|
| 1 | `10_CI_CD/01_Pipeline.png` | GitHub repository, Actions, latest run | Lint, unit and contract job |
| 2 | `02_Scenarios/Scenario_2d_Invoice_PDF.png` | `billing`, Invoices, open one, **Open PDF** | Itemised invoice |

Azure portal pictures (resources, container app, scale rule, registry, Key Vault) need a new deployment. The resource group was deleted on 17 December.
