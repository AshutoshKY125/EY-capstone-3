# Runbook

Dashboards: http://127.0.0.1:18093. Alerts: http://127.0.0.1:18092/alerts. On-call channel: http://127.0.0.1:18095.
Follow one request everywhere with its correlation id: `{service_name=~".+"} | correlation_id="c-..."` in Loki.

| Alert | Meaning | Confirm | Mitigate | Escalate to |
|---|---|---|---|---|
| <a id="servicedown"></a>ServiceDown (Sev 1) | A health endpoint does not answer | Dashboard 1, availability; `docker compose ps` or the revision state on Azure | Restart; roll back with the previous image tag | Service owner |
| <a id="highfailurerate"></a>HighFailureRate (Sev 2) | More than 5% of requests fail | Dashboard 2, errors by operation; open a failed trace | Roll back if a release was recent; restart; scale out | Service owner |
| <a id="bookinglatency"></a>BookingLatency (Sev 3) | Booking p95 above 800 ms | Dashboard 2, database p95; look for long `db` spans | End the blocking query; scale the appointment service or database | Service owner |
| <a id="deadlettermessages"></a>DeadLetterMessages (Sev 2) | An event could not be processed | Dashboard 4; Platform page, failed work, error code | Fix the consumer or data, then Replay. A malformed event is not replayed | Service owner |
| <a id="eventbacklog"></a>EventBacklog (Sev 2) | Lab or prescription events are waiting | Dashboard 4, waiting messages; is the consumer up? | Start or scale the consumer; find the slow query | Platform owner |
| <a id="criticallabalertlate"></a>CriticalLabAlertLate (Sev 1) | A critical value was not acknowledged in 10 minutes | Dashboard 3, critical alerts; doctor's Critical results page | Phone the doctor; page the clinical lead; then fix the failing hop | Clinical lead |
| <a id="containerinstability"></a>ContainerInstability (Sev 2) | More than 3 restarts in 15 minutes | Dashboard 1, restarts and memory; container log | Roll back; raise the memory limit | Service owner |
| <a id="databasepressure"></a>DatabasePressure (Sev 3) | CPU above 85% or connections above 80% | Dashboard 2, connections per database | Reduce the pool size; end idle sessions; scale up | Platform owner |
| <a id="llmerrors"></a>LLMErrors (Sev 3) | More than 10% of model calls fail | Dashboard 5, model errors by code | 429: reduce parallel use or raise quota. Other: check the deployment name. Booking works without the assistant | Platform owner |
| <a id="guardrailspike"></a>GuardrailSpike (Sev 3) | Unusually many blocks | Dashboard 5, blocks by rule | Red flags: check nurse capacity. Injection: see SuspiciousAccess | AI lead |
| <a id="suspiciousaccess"></a>SuspiciousAccess (Sev 2) | More than 10 rejected requests in 5 minutes | Dashboard 6, security log: which role and service | Disable the account; block the source; review the audit trail | Security contact |
| <a id="tokenbudget"></a>TokenBudget (Sev 3) | An agent used 80% of its daily tokens | Dashboard 5, tokens by agent | Find the caller; the agent stops at 100% and normal screens keep working | AI lead |
