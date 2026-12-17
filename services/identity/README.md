# identity-service

Identity and Access service: sign-in, token issue, roles.

**Rule to know:** Passwords are hashed with Argon2. Five failed sign-ins lock the account for five minutes.

| Method | Path |
|---|---|
| GET | `/health` |
| GET | `/ready` |
| POST | `/v1/auth/login` |
| POST | `/v1/auth/token` |
| GET | `/v1/auth/me` |
| GET | `/v1/roles` |
| GET | `/v1/users` |
| GET | `/.well-known/jwks.json` |

Every service also has `/v1/ops/failed-work`, its replay endpoint and `/v1/ops/audit`.
Full contract: [openapi.json](openapi.json).

| Events | |
|---|---|
| Publishes | none |
| Consumes | none |

## Run and test

```powershell
docker compose up -d --build identity-service
```

end-to-end tests are in the repository's `tests/` folder.

## Configuration

`SERVICE_NAME`, `DATABASE_URL`, `BROKER_URL` or `SERVICEBUS_NAMESPACE`, `SERVICE_CLIENT_SECRET`,
`PATIENT_REF_HMAC_KEY`, `JWT_PRIVATE_KEY_B64`, `DEMO_PASSWORD` (seed only), `TOKEN_SECONDS`.
