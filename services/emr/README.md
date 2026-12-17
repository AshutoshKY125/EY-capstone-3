# emr-service

Clinical Records (EMR) service: encounters, vitals, notes, orders, prescriptions and summaries.

**Rule to know:** Every note amendment is a new version. A summary has no effect until a doctor approves it.

| Method | Path |
|---|---|
| GET | `/health` |
| GET | `/ready` |
| POST | `/v1/encounters` |
| GET | `/v1/encounters` |
| GET | `/v1/encounters/{encounter_id}` |
| POST | `/v1/encounters/{encounter_id}/start` |
| POST | `/v1/encounters/{encounter_id}/vitals` |
| POST | `/v1/encounters/{encounter_id}/notes` |
| POST | `/v1/encounters/{encounter_id}/orders` |
| POST | `/v1/encounters/{encounter_id}/close` |
| POST | `/v1/prescriptions` |
| GET | `/v1/prescriptions/{prescription_id}` |
| GET | `/v1/allergies` |
| POST | `/v1/allergies` |
| POST | `/v1/documents` |
| GET | `/v1/documents` |
| POST | `/v1/documents/{document_id}/review` |

Every service also has `/v1/ops/failed-work`, its replay endpoint and `/v1/ops/audit`.
Full contract: [openapi.json](openapi.json).

| Events | |
|---|---|
| Publishes | EncounterClosed, LabOrdered, PrescriptionIssued |
| Consumes | PatientRegistered, PatientCheckedIn, LabResultReady, MedicationDispensed, PatientAdmitted, PatientDischarged |

## Run and test

```powershell
docker compose up -d --build emr-service
```

end-to-end tests are in the repository's `tests/` folder.

## Configuration

`SERVICE_NAME`, `DATABASE_URL`, `BROKER_URL` or `SERVICEBUS_NAMESPACE`, `SERVICE_CLIENT_SECRET`,
`PATIENT_REF_HMAC_KEY`.
