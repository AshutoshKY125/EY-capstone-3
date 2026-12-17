# Error catalogue

Every API returns `{"error": {"code", "message", "correlation_id"}}`. The code is also on the span and in the log.

| Code | HTTP | Cause | Retried | Alert |
|---|---|---|---|---|
| DEP_TIMEOUT, DEP_UNAVAILABLE | 503, 504 | Another service is slow or down | Reads: 3 tries with backoff, then circuit breaker | HighFailureRate |
| DB_ERROR | 503 | Database connection failed | By the caller | HighFailureRate |
| DB_CONFLICT, SLOT_TAKEN, BED_TAKEN, INVALID_STATE | 409 | Concurrent or out-of-order change | No | No |
| EVENT_PUBLISH_FAILED | - | Broker is down | Yes, from the outbox | EventBacklog |
| EVENT_DEAD_LETTER | - | Event failed 5 deliveries or is malformed | Replay by an operator | DeadLetterMessages |
| AUTH_INVALID | 401 | Missing, expired or forged token | No | SuspiciousAccess |
| AUTH_FORBIDDEN | 403 | Role or patient scope | No | SuspiciousAccess |
| VALIDATION_ERROR | 422 | Invalid input | No | No |
| RATE_LIMITED | 429 | Too many requests from one user | After a minute | No |
| LLM_RATE_LIMIT, LLM_TIMEOUT, LLM_UNAVAILABLE | 429, 503 | Model quota, slow answer or wrong deployment | 2 tries | LLMErrors |
| GUARDRAIL_BLOCKED | 422 | A safety rule stopped the action | No | GuardrailSpike |
| APPROVAL_EXPIRED | 409 | Nobody decided in time | Administrator is told | No |
| CONFIG_ERROR | 503 | Missing setting | No | ServiceDown |
