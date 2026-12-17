# Query pack

The guide's reference queries in PromQL and LogQL (1 to 6), and the team's own (7 to 12). Paste them in Grafana, Explore.

| # | Question | Source | Query |
|---|---|---|---|
| 1 | Failure rate per service | Prometheus | `sum by (service_name) (rate(http_server_duration_count{http_status_code=~"5.."}[15m])) / sum by (service_name) (rate(http_server_duration_count[15m]))` |
| 2 | p95 by operation | Prometheus | `topk(15, histogram_quantile(0.95, sum by (le, service_name, http_target) (rate(http_server_duration_bucket[6h]))))` |
| 3 | One business flow across services | Loki | `{service_name=~".+"} \| correlation_id="c-8841"` |
| 4 | Agent runs, blocks, approvals | Prometheus | `sum by (agent, status) (increase(sh_agent_runs[1h]))` |
| 5 | Forbidden access by role | Loki | `sum by (user_role) (count_over_time({service_name=~".+"} \|= "access.denied" [24h]))` |
| 6 | Dead-letter messages | Prometheus | `rabbitmq_detailed_queue_messages{queue=~".*dlq"}` |
| 7 | Slowest endpoints today | Prometheus | `topk(5, sum by (service_name, http_target) (rate(http_server_duration_sum[24h])) / sum by (service_name, http_target) (rate(http_server_duration_count[24h])))` |
| 8 | Admission saga progress | Prometheus | `sum by (event_type, service) (increase(sh_events_consumed{event_type=~"Patient(Admitted\|Discharged)\|InvoiceGenerated"}[24h]))` |
| 9 | Slowest human approvals | Prometheus | `histogram_quantile(0.95, sum by (le, agent) (increase(sh_agent_approval_wait_ms_bucket[24h])))` |
| 10 | Cost per agent today (USD) | Prometheus | `sum by (agent) (increase(sh_llm_tokens{kind="in"}[24h])) * 2 / 1e6 + sum by (agent) (increase(sh_llm_tokens{kind="out"}[24h])) * 8 / 1e6` |
| 11 | All errors of one trace | Loki | `{service_name=~".+"} \| trace_id="<id>" \| detected_level="error"` |
| 12 | Tool calls that failed | Loki | `{service_name=~".+"} \|= "tool.call" \| status="failed"` |
