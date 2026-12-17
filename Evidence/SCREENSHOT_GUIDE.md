# Screenshot guide

## Already in this folder

| Folder | Content |
|---|---|
| `01_Application` | Sign-in, assistant, red flag, nurse task, platform status, audit trail |
| `02_Scenarios` | Scenarios 1 to 5 |
| `03_Dashboards` | All six dashboards with live data |
| `04_Alerts` | Alert rules and alerts received by the on-call channel |
| `05_Traces_and_Logs` | One booking traced from gateway to services |
| `06_Incident_Drills` | Alert and dashboard for each of the five drills |
| `07_Azure_Deployment` | The app on its public Azure address, and the resource list |

## To take by hand

Must have:

| # | File name | Where | What must be visible |
|---|---|---|---|
| 1 | `07_Azure_Deployment/04_Portal_Resources.png` | portal.azure.com, Resource groups, **Azure**, filter by `capstone3` | The project's resources |
| 2 | `07_Azure_Deployment/05_Container_App_Running.png` | Portal, `ashu-capstone3-appointment`, Revisions and replicas | Healthy revision, image tag |
| 3 | `07_Azure_Deployment/06_Scale_Rule.png` | Same app, Scale | Minimum, maximum and HTTP rule |
| 4 | `07_Azure_Deployment/07_Registry_Images.png` | Portal, `acrashucapstone3`, Repositories, `agents` | Tags with commit ids |
| 5 | `07_Azure_Deployment/08_Key_Vault_Access.png` | Portal, `kv-ashu-capstone3`, Access control, Role assignments | Managed identities; never open a secret value |
| 6 | `08_CI_CD/01_Pipeline.png` | GitHub repository, Actions, latest run | Lint, unit and contract job |
| 7 | `05_Traces_and_Logs/Event_Trace.png` | http://127.0.0.1:18093, Explore, Tempo, TraceQL `{ name = "event.consume" }`, open a trace | Producer and consumer in one trace |
| 8 | `05_Traces_and_Logs/Logs_By_Correlation_Id.png` | Grafana, Explore, Loki, `{service_name=~".+"} \| correlation_id="<id>"` | One flow across services |

Good to have:

| # | File name | Where | What must be visible |
|---|---|---|---|
| 9 | `05_Traces_and_Logs/Service_Map.png` | Grafana, dashboard 2, last panel | Service map |
| 10 | `04_Alerts/RabbitMQ_Dead_Letter.png` | http://127.0.0.1:18672, Queues, filter `dlq` (user `hospital`, `BROKER_PASSWORD` in `.env`) | Dead-letter queues |
| 11 | `07_Azure_Deployment/09_Foundry_Models.png` | ai.azure.com, Foundry-Ashu, Deployments | gpt-4.1 and the embedding model |
| 12 | `07_Azure_Deployment/10_Search_Index.png` | Portal, `srch-ashu-capstone3`, Indexes | `hospital-knowledge`, 50 documents |
| 13 | `08_Tests/Test_Run.png` | Terminal, `.venv\Scripts\python -m pytest tests -v` | 39 passed |
| 14 | `02_Scenarios/Scenario_2d_Invoice_PDF.png` | `billing`, Invoices, open one, **Open PDF** | Itemised invoice |
