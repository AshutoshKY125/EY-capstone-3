# Design note

## Service boundaries
Each service owns one business capability and its own database and login. Copies of foreign data are limited to ids. Lab values stay in Lab: the EMR stores a reference. Dose instructions stay in the EMR: Pharmacy reads them when needed.

## Events
Facts travel as events through an outbox, questions as API calls. Booking needs only Identity, Doctor and Appointment, so an outage elsewhere does not stop it. The admission saga uses choreography; `AdmissionCancelled` is its compensation.

## Agents

| Agent | Autonomy | Tools | What code decides, not the model |
|---|---|---|---|
| Orchestrator | Routes only | Booking tools, after confirmation | Red flags, injection, privacy, confirmation, budget |
| Concierge | L3 after confirmation | search_slots, list_my_appointments | Only slots returned by a tool can be offered |
| Triage | L1 | get_vitals, get_allergies | Emergencies and the lowest urgency the vitals allow |
| Clinical documentation | L2 | get_encounter, get_result, save_summary_draft | Statements without a known record id are dropped |
| Lab results | L3 alert, L2 text | get_result, notify_doctor, save_explanation_draft | The critical alert uses no model; numbers must match |
| Pharmacy safety | L1 | get_prescription, get_allergies, check_stock | Allergy conflicts; a warning without a source is dropped |
| Billing | L2 | get_invoice, precheck_claim | Amounts must exist on the invoice; claim rules |
| Operations | L1 | Four aggregate queries, in parallel | Surge limits; a figure no query returned removes the point |

The caller's token is used for every tool call and is never stored in workflow state. An approved action runs as the person who approved it.

**Self-hosted and Foundry-hosted.** The bill explanation can run in both places. Self-hosted gives typed output, one trace and full control. Foundry runs the model loop and stores the thread, which the platform deletes after each answer. Tools run on our side in both cases.

## Controls and data protection

| Control | Supports |
|---|---|
| Role matrix and patient scope inside every service | Access limitation |
| Append-only audit with purpose and outcome | Accountability |
| Consent required at registration and for saved preferences | Lawful processing |
| Pseudonymous `patient_ref`; no names or notes in telemetry | Data minimisation |
| Encrypted insurance id; secrets in Key Vault; managed identities | Security of processing |

No regulatory compliance is claimed. Retention: telemetry 30 days; clinical and audit records follow hospital policy. Deletion on request would anonymise the patient record and keep the audit trail.

## Trade-offs and deviations from the guide

| Decision | Reason |
|---|---|
| Grafana, Prometheus, Loki and Tempo instead of Application Insights and Workbooks | Project owner's choice. Telemetry uses OpenTelemetry, so an Azure exporter can be added by configuration |
| RabbitMQ on Azure instead of Service Bus | The subscription has not registered `Microsoft.ServiceBus`. The Service Bus transport and templates are written but have not been run |
| No API Management in front of the gateway | `Microsoft.ApiManagement` is not registered. The gateway itself checks tokens, rate, size and correlation id |
| One image for all agents | Same dependencies; each still runs as its own app with its own A2A card |

## Improvements
Run the monitoring stack on Azure, add private endpoints for data services, and move to Service Bus for durable messages.
