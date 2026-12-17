# patient-service

Patient service: registration, demographics, consent and search.

**Rule to know:** Duplicate check on name, date of birth and phone. The insurance id is encrypted in the database.

| Method | Path |
|---|---|
| GET | `/health` |
| GET | `/ready` |
| POST | `/v1/patients` |
| GET | `/v1/patients` |
| GET | `/v1/patients/{patient_id}` |
| PUT | `/v1/patients/{patient_id}` |

Every service also has `/v1/ops/failed-work`, its replay endpoint and `/v1/ops/audit`.
Full contract: [openapi.json](openapi.json).

| Events | |
|---|---|
| Publishes | PatientRegistered |
| Consumes | none |

## Run and test

```powershell
docker compose up -d --build patient-service
```

end-to-end tests are in the repository's `tests/` folder.

## Configuration

`SERVICE_NAME`, `DATABASE_URL`, `BROKER_URL` or `SERVICEBUS_NAMESPACE`, `SERVICE_CLIENT_SECRET`,
`PATIENT_REF_HMAC_KEY`, `FIELD_ENCRYPTION_KEY`.
