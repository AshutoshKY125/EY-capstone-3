# doctor-staff-service

Doctor and Staff service: departments, doctors, weekly schedules and slots.

**Rule to know:** Slots are generated from the weekly schedule; the seed keeps three weeks open.

| Method | Path |
|---|---|
| GET | `/health` |
| GET | `/ready` |
| GET | `/v1/departments` |
| GET | `/v1/doctors` |
| PUT | `/v1/doctors/{doctor_id}/schedule` |
| GET | `/v1/doctors/{doctor_id}/slots` |
| GET | `/v1/slots` |
| POST | `/v1/slots` |
| GET | `/v1/slots/{slot_id}` |
| PUT | `/v1/slots/{slot_id}` |

Every service also has `/v1/ops/failed-work`, its replay endpoint and `/v1/ops/audit`.
Full contract: [openapi.json](openapi.json).

| Events | |
|---|---|
| Publishes | none |
| Consumes | AppointmentBooked, AppointmentRescheduled, AppointmentCancelled |

## Run and test

```powershell
docker compose up -d --build doctor-staff-service
```

end-to-end tests are in the repository's `tests/` folder.

## Configuration

`SERVICE_NAME`, `DATABASE_URL`, `BROKER_URL` or `SERVICEBUS_NAMESPACE`, `SERVICE_CLIENT_SECRET`,
`PATIENT_REF_HMAC_KEY`.
