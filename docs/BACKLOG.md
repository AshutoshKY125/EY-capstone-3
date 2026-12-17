# Backlog

Written on 17 December 2026, after the build, from the plan and the guide's phases. It was not kept as a live board during development.
Open items are also tracked as issues in the GitHub repository.

Priority: **M** must, **S** should, **C** could. Every "Done" item has a test named in [SCORINGCHECK.md](SCORINGCHECK.md).

## Done

| # | Story | Guide phase | Priority |
|---|---|---|---|
| 1 | As a developer I create a new service from one template, so that all services behave the same | 3 | M |
| 2 | As any user I sign in and see only what my role allows | 4 | M |
| 3 | As a receptionist I register a patient without creating a duplicate | 5 | M |
| 4 | As a patient I book, move and cancel a visit, and two people never get the same slot | 5 | M |
| 5 | As a doctor I record a consultation, order tests and prescribe | 6 | M |
| 6 | As a lab technician I enter results, and critical values reach the doctor at once | 6 | M |
| 7 | As a pharmacist I verify and dispense, and low stock is reported | 6 | M |
| 8 | As a billing officer I get an invoice from the recorded charges and pre-check a claim | 7 | M |
| 9 | As a nurse I admit, transfer and discharge | 7 | M |
| 10 | As an engineer I can stop any consumer and lose no event | 8 | M |
| 11 | As a patient I book by chat and confirm before anything is changed | 12, 13 | M |
| 12 | As a nurse I receive red-flag cases immediately, decided by rules | 13 | M |
| 13 | As a doctor I approve every AI draft before it is used | 14 | M |
| 14 | As an engineer I follow one request through all services and agents | 11, 15 | M |
| 15 | As on-call I am alerted and follow a runbook | 16 | M |
| 16 | As an engineer I know why booking was slow, and it is faster | 17 | S |

## Open

| # | Item | Guide phase | Priority | Waiting for |
|---|---|---|---|---|
| 17 | Redeploy to Azure in a clean resource group (T10) | 2, 10 | M | A resource group with the Owner role |
| 18 | Run the golden sets (350 requests) and fix what fails | 17 | M | A gpt-4.1 deployment |
| 19 | Azure telemetry: workbooks, alerts, availability tests from two locations | 11, 15, 16 | M | 17 |
| 20 | First run of the pipeline's deploy stages | 10 | M | 17 |
| 21 | Move events from RabbitMQ to Service Bus | 2, 8 | M | Registration of Microsoft.ServiceBus |
| 22 | Put API Management in front of the gateway | 2, 4 | S | Registration of Microsoft.ApiManagement |
| 23 | Compare the Foundry-hosted agent with the self-hosted one | 14 | S | 17 |
| 24 | Meet the 800 ms booking target with 200 users | 17 | S | More processor capacity than one shared computer |
| 25 | Screen for a doctor's weekly availability (the API exists) | 5 | C | - |

## Definition of Done

Tests pass; `/health` and `/ready` work; traces, metrics and JSON logs are emitted; README and `openapi.json` are present;
role and patient-scope checks are enforced; no secrets or personal data in logs.
