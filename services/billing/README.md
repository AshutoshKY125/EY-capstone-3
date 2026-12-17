# billing-service

Billing and Insurance service: charges from events, invoices, payments and claims.

**Rule to know:** Each charge has a unique source reference, so a repeated event cannot bill twice.

| Method | Path |
|---|---|
| GET | `/health` |
| GET | `/ready` |
| GET | `/v1/charges` |
| POST | `/v1/invoices` |
| GET | `/v1/invoices` |
| GET | `/v1/invoices/{invoice_id}` |
| GET | `/v1/invoices/{invoice_id}/pdf` |
| POST | `/v1/invoices/{invoice_id}/payments` |
| POST | `/v1/claims/precheck` |
| POST | `/v1/claims` |

Every service also has `/v1/ops/failed-work`, its replay endpoint and `/v1/ops/audit`.
Full contract: [openapi.json](openapi.json).

| Events | |
|---|---|
| Publishes | InvoiceGenerated, PaymentReceived |
| Consumes | PatientRegistered, EncounterClosed, LabResultReady, MedicationDispensed, PatientAdmitted, PatientDischarged, AdmissionCancelled |

## Run and test

```powershell
docker compose up -d --build billing-service
```

Business rules in `tests/`; end-to-end tests are in the repository's `tests/` folder.

## Configuration

`SERVICE_NAME`, `DATABASE_URL`, `BROKER_URL` or `SERVICEBUS_NAMESPACE`, `SERVICE_CLIENT_SECRET`,
`PATIENT_REF_HMAC_KEY`, `DOCUMENT_DIR` locally or `BLOB_ACCOUNT_URL` and `BLOB_CONTAINER` on Azure.
