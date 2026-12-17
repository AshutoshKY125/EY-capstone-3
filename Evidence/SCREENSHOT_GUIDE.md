# Screenshot guide

## Already in this folder

Every picture is one laptop screen, 1440 x 900. A page longer than that is split into `_Part_1`, `_Part_2` and so on.

| Folder | Content |
|---|---|
| `01_Application` | Sign-in, assistant, red flag, nurse task, platform status, audit trail |
| `02_Scenarios` | Scenarios 1 to 5 |
| `03_Dashboards` | All six dashboards with live data |
| `04_Alerts` | Alert rules and alerts received by the on-call channel |
| `05_Traces_and_Logs` | A booking traced from the gateway to the services, an event with its consumers in one trace, and logs of one flow by correlation id |
| `06_Incident_Drills` | Alert and dashboard for each of the five drills |
| `07_Azure_Deployment` | The app on its public Azure address, and the resource list |

## To take by hand

Use the browser at full screen and 100% zoom, and capture only the visible screen.

**The Azure apps and registry were removed on 17 December. Pictures 2, 3 and 4 need a new deployment. Pictures 1, 5 and 9 are possible only while the remaining resources exist.**

Must have:

| # | File name | Where | What must be visible |
|---|---|---|---|
| 1 | `07_Azure_Deployment/04_Portal_Resources.png` | portal.azure.com, Resource groups, **Azure**, filter by `capstone3` | The project's resources |
| 2 | `07_Azure_Deployment/05_Container_App_Running.png` | Portal, `ashu-capstone3-appointment`, Revisions and replicas | Healthy revision, image tag |
| 3 | `07_Azure_Deployment/06_Scale_Rule.png` | Same app, Scale | Minimum, maximum and HTTP rule |
| 4 | `07_Azure_Deployment/07_Registry_Images.png` | Portal, `acrashucapstone3`, Repositories, `agents` | Tags with commit ids |
| 5 | `07_Azure_Deployment/08_Key_Vault_Access.png` | Portal, `kv-ashu-capstone3`, Access control, Role assignments | Managed identities; never open a secret value |
| 6 | `08_CI_CD/01_Pipeline.png` | GitHub repository, Actions, latest run | Lint, unit and contract job |

Good to have:

| # | File name | Where | What must be visible |
|---|---|---|---|
| 7 | `04_Alerts/RabbitMQ_Dead_Letter.png` | http://127.0.0.1:18672, Queues, filter `dlq` (user `hospital`, `BROKER_PASSWORD` in `.env`) | Dead-letter queues |
| 8 | `07_Azure_Deployment/09_Foundry_Models.png` | ai.azure.com, Foundry-Ashu, Deployments | gpt-4.1 and the embedding model |
| 9 | `07_Azure_Deployment/10_Search_Index.png` | Portal, `srch-ashu-capstone3`, Indexes | `hospital-knowledge`, 50 documents |
| 10 | `08_Tests/Test_Run.png` | Terminal, `.venv\Scripts\python -m pytest tests -v` | 64 or 65 passed |
| 11 | `02_Scenarios/Scenario_2d_Invoice_PDF.png` | `billing`, Invoices, open one, **Open PDF** | Itemised invoice |
