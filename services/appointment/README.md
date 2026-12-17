# appointment-service

Appointment service: booking, rescheduling, cancellation, check-in and waiting list.

**Rule to know:** A partial unique index allows one active booking per slot; the loser of a race gets 409.

| Method | Path |
|---|---|
| GET | `/health` |
| GET | `/ready` |
| GET | `/v1/appointments/slots` |
| POST | `/v1/appointments` |
| GET | `/v1/appointments` |
| GET | `/v1/appointments/{appointment_id}` |
| PUT | `/v1/appointments/{appointment_id}` |
| POST | `/v1/appointments/{appointment_id}/checkin` |
| POST | `/v1/waiting-list` |
| GET | `/v1/waiting-list` |

Every service also has `/v1/ops/failed-work`, its replay endpoint and `/v1/ops/audit`.
Full contract: [openapi.json](openapi.json).

| Events | |
|---|---|
| Publishes | AppointmentBooked, AppointmentCancelled, AppointmentRescheduled, PatientCheckedIn, WaitingListOffered |
| Consumes | none |

## Run and test

```powershell
docker compose up -d --build appointment-service
```

end-to-end tests are in the repository's `tests/` folder.

## Configuration

`SERVICE_NAME`, `DATABASE_URL`, `BROKER_URL` or `SERVICEBUS_NAMESPACE`, `SERVICE_CLIENT_SECRET`,
`PATIENT_REF_HMAC_KEY`.
