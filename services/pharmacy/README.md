# pharmacy-service

Pharmacy and Inventory service: verification queue, dispensing and stock.

**Rule to know:** Stock cannot go below zero. The low-stock event is sent once, when the level is crossed.

| Method | Path |
|---|---|
| GET | `/health` |
| GET | `/ready` |
| GET | `/v1/pharmacy/queue` |
| POST | `/v1/pharmacy/queue/{prescription_id}/verify` |
| POST | `/v1/dispense` |
| GET | `/v1/stock` |
| POST | `/v1/stock/{drug_id}/receive` |

Every service also has `/v1/ops/failed-work`, its replay endpoint and `/v1/ops/audit`.
Full contract: [openapi.json](openapi.json).

| Events | |
|---|---|
| Publishes | MedicationDispensed, StockBelowReorderLevel |
| Consumes | PrescriptionIssued |

## Run and test

```powershell
docker compose up -d --build pharmacy-service
```

Business rules in `tests/`; end-to-end tests are in the repository's `tests/` folder.

## Configuration

`SERVICE_NAME`, `DATABASE_URL`, `BROKER_URL` or `SERVICEBUS_NAMESPACE`, `SERVICE_CLIENT_SECRET`,
`PATIENT_REF_HMAC_KEY`.
