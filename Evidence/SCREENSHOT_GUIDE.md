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
| `07_Azure_Deployment` | Azure portal, registry, databases, application map, workbooks, alert rules and pipeline (`Portal_*`). Text proofs: resources, apps, images, fired alerts, availability tests, privacy search. The four pictures show the first deployment of 17 December |
| `08_Tests` | One database per service |
| `09_Security_and_Agents` | Blocked injection and privacy requests, agent cards (A2A) and MCP tools |

## How the pictures answer the guide

| Guide asks for | Files |
|---|---|
| Six dashboards with live data (7.6, 12.1) | `03_Dashboards`, taken in Grafana. Dashboards 3 to 6 show 16:40 to 17:15 on 17 December, when the agents could still run |
| Alert, dashboard and trace per drill (7.11) | `06_Incident_Drills/Drill_1` to `Drill_5`, on the local platform |
| Application map (Phase 15) | `Dashboard_2`, panel "Service map" |
| End-to-end transaction (Phase 15) | `05_Traces_and_Logs` |
| Restart visible on a dashboard (T8) | `T8_Replica_Restart_Dashboard_Part_2`, panel "Restarts" |
| Live Metrics, Application map (Phase 15) | To take by hand, see below |

## To take by hand

Full screen, 100% zoom, with the browser's address bar visible. Set the portal to English. In each workbook set **Time range** to the last 4 or 12 hours, so that it covers the test runs.

**Must have**

| # | Save as (in `07_Azure_Deployment`) | Where | What must be visible |
|---|---|---|---|
| 1 | `Portal_01_Resource_Group.png` | portal.azure.com, resource group **Azure**, Overview, filter `ashu` | The project's resources |
| 2 | `Portal_02_Container_Apps.png` | portal.azure.com, resource group **Azure**, `cae-ashu-capstone3`, Apps | Apps running |
| 3 | `Portal_03_App_Revision.png` | `ashu-capstone3-appointment`, Revisions and replicas | Active revision |
| 4 | `Portal_04_Scale_Rule.png` | `ashu-capstone3-appointment`, Scale | Minimum 1, maximum 5, HTTP rule |
| 5 | `Portal_05_Registry_Images.png` | `acrashucapstone3`, Repositories, `agents` | Tags with commit ids |
| 6 | `Portal_06_Key_Vault_Names.png` | `kv-ashu-capstone3-r2`, Access control (IAM), Role assignments | Managed identities. Never open a secret value |
| 7 | `Portal_07_Databases.png` | `pg-ashu-capstone3`, Databases | One database per service |
| 8 | `Portal_08_Application_Map.png` | `appi-ashu-capstone3`, Investigate, Application map | Services and their links |
| 9 | `Portal_09_Transaction.png` | `appi-ashu-capstone3`, Investigate, Transaction search, open a `POST /v1/chat` request | End-to-end transaction through gateway, agent, tools and service |
| 10 | `Portal_10_Workbook_1.png` to `Portal_10_Workbook_6.png` | `appi-ashu-capstone3`, Monitoring, Workbooks, "Ashu Capstone3 - 1" to "- 6" | Each workbook with data, time range and service filter |
| 16 | `Portal_16_Availability.png` | `appi-ashu-capstone3`, Investigate, Availability | Two tests, three locations |
| 17 | `Portal_17_Alerts_Fired.png` | portal.azure.com, resource group **Azure**, Monitoring, Alerts | Set **Alert condition** to all and search `ashu`: suspicious-access, booking-latency, guardrail-spike |
| 18 | `Portal_18_Alert_Rules.png` | The same page, **Alert rules**, filter `ashu` | Twelve rules |
| 19 | `Portal_19_Pipeline.png` | github.com/AshutoshKY125/EY-capstone-3, Actions, latest run | All stages green, with the deployment |
| 20 | `Portal_20_Live_App.png` | https://ashu-capstone3-web.livelysmoke-f82f1157.eastus2.azurecontainerapps.io, sign in as `admin`, Platform | All services ready, Azure address visible |

**Good to have**

| # | Save as | Where | What must be visible |
|---|---|---|---|
| 21 | `Portal_21_Live_Metrics.png` | `appi-ashu-capstone3`, Investigate, Live metrics | May stay empty: telemetry arrives through a collector, which Live Metrics does not support |
| 22 | `Portal_22_Foundry_Models.png` | ai.azure.com, `foundry-ashu-capstone3`, Deployments | gpt-4.1 and text-embedding-3-small |
| 23 | `Portal_23_Search_Index.png` | `srch-ashu-capstone3`, Indexes | `hospital-knowledge`, 50 documents |
| 24 | `Portal_24_Query_Pack.png` | `log-ashu-capstone3`, Logs, Queries hub | The saved queries |
| 25 | `../02_Scenarios/Scenario_2d_Invoice_PDF.png` | The app as `billing`, Invoices, open one, **Open PDF** | Itemised invoice |

The password of the demo users on Azure is the value `demo-password` in the file `.env.azure`. Do not show it in a picture.
