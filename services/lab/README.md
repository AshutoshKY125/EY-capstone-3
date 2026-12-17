# lab-service

Lab service: orders, samples, results, reference ranges and critical-value alerts.

**Rule to know:** Critical limits are checked before the reference range. Patients see results only after a doctor releases them.

| Method | Path |
|---|---|
| GET | `/health` |
| GET | `/ready` |
| GET | `/v1/lab/tests` |
| GET | `/v1/lab/orders` |
| GET | `/v1/lab/orders/{order_id}` |
| POST | `/v1/lab/orders/{order_id}/collect` |
| POST | `/v1/lab/orders/{order_id}/results` |
| GET | `/v1/lab/critical-alerts` |
| POST | `/v1/lab/critical-alerts/{alert_id}/acknowledge` |
| POST | `/v1/lab/orders/{order_id}/explanation` |
| POST | `/v1/lab/explanations/{explanation_id}/review` |

Every service also has `/v1/ops/failed-work`, its replay endpoint and `/v1/ops/audit`.
Full contract: [openapi.json](openapi.json).

| Events | |
|---|---|
| Publishes | CriticalLabValueDetected, LabResultReady |
| Consumes | LabOrdered |

## Run and test

```powershell
docker compose up -d --build lab-service
```

Business rules in `tests/`; end-to-end tests are in the repository's `tests/` folder.

## Configuration

`SERVICE_NAME`, `DATABASE_URL`, `BROKER_URL` or `SERVICEBUS_NAMESPACE`, `SERVICE_CLIENT_SECRET`,
`PATIENT_REF_HMAC_KEY`, `CRITICAL_ACK_MINUTES` (default 10).
