# bed-ward-service

Bed and Ward service: beds, admission, transfer, discharge and occupancy.

**Rule to know:** The database allows one active patient per bed and one active bed per patient.

| Method | Path |
|---|---|
| GET | `/health` |
| GET | `/ready` |
| GET | `/v1/wards/occupancy` |
| GET | `/v1/beds` |
| PUT | `/v1/beds/{bed_id}` |
| GET | `/v1/admissions` |
| POST | `/v1/admissions` |
| POST | `/v1/admissions/{admission_id}/transfer` |
| POST | `/v1/admissions/{admission_id}/discharge` |
| POST | `/v1/admissions/{admission_id}/cancel` |

Every service also has `/v1/ops/failed-work`, its replay endpoint and `/v1/ops/audit`.
Full contract: [openapi.json](openapi.json).

| Events | |
|---|---|
| Publishes | AdmissionCancelled, PatientAdmitted, PatientDischarged |
| Consumes | none |

## Run and test

```powershell
docker compose up -d --build bed-ward-service
```

Business rules in `tests/`; end-to-end tests are in the repository's `tests/` folder.

## Configuration

`SERVICE_NAME`, `DATABASE_URL`, `BROKER_URL` or `SERVICEBUS_NAMESPACE`, `SERVICE_CLIENT_SECRET`,
`PATIENT_REF_HMAC_KEY`.
