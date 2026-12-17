# notification-service

Notification service: templates, scheduled reminders and delivery through mock providers.

**Rule to know:** A dedupe key per event and template prevents repeated messages. Contacts are stored masked.

| Method | Path |
|---|---|
| GET | `/health` |
| GET | `/ready` |
| GET | `/v1/notifications` |
| POST | `/v1/notifications` |
| GET | `/v1/notifications/{notification_id}` |

Every service also has `/v1/ops/failed-work`, its replay endpoint and `/v1/ops/audit`.
Full contract: [openapi.json](openapi.json).

| Events | |
|---|---|
| Publishes | none |
| Consumes | PatientRegistered, AppointmentBooked, AppointmentRescheduled, AppointmentCancelled, WaitingListOffered, LabResultReady, CriticalLabValueDetected, StockBelowReorderLevel, PatientAdmitted, PatientDischarged, AdmissionCancelled, InvoiceGenerated, PaymentReceived |

## Run and test

```powershell
docker compose up -d --build notification-service
```

Business rules in `tests/`; end-to-end tests are in the repository's `tests/` folder.

## Configuration

`SERVICE_NAME`, `DATABASE_URL`, `BROKER_URL` or `SERVICEBUS_NAMESPACE`, `SERVICE_CLIENT_SECRET`,
`PATIENT_REF_HMAC_KEY`, `MOCK_FAIL_RECIPIENTS` (comma-separated ids, for failure tests).
