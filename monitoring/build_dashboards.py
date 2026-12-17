"""Generates the six dashboards of guide 7.6. Run after changing a panel: python monitoring/build_dashboards.py"""
import json
from pathlib import Path

S = 'service_name=~"$service"'
P95 = "histogram_quantile({q}, sum by (le, {by}) (rate({m}_bucket{{{f}}}[$__rate_interval])))"


def p(metric, by="service_name", flt=S, q=0.95):
    return P95.format(m=metric, by=by, f=flt, q=q)


def inc(metric, by, flt=""):
    return f"sum by ({by}) (increase({metric}{{{flt}}}[$__range]))"


# (title, type, unit, [(expr, legend)], width)
BOARDS = {
    "1 Platform and Service Health": [
        ("Gateway availability (SLO 99.5%)", "stat", "percentunit", [('avg_over_time(max(httpcheck_status{http_url=~".*gateway.*",http_status_class="2xx"})[$__range:10s])', "")], 6),
        ("Booking under 800 ms (SLO 95%)", "stat", "percentunit", [('sum(increase(http_server_duration_bucket{service_name="appointment-service",http_method="POST",http_target="/v1/appointments",le="750.0"}[$__range])) / sum(increase(http_server_duration_count{service_name="appointment-service",http_method="POST",http_target="/v1/appointments"}[$__range]))', "")], 6),
        ("Booking success (SLO 99%)", "stat", "percentunit", [('1 - (sum(increase(http_server_duration_count{service_name="appointment-service",http_method="POST",http_status_code=~"5.."}[$__range])) or vector(0)) / sum(increase(http_server_duration_count{service_name="appointment-service",http_method="POST"}[$__range]))', "")], 6),
        ("Firing alerts", "stat", "short", [('count(ALERTS{alertstate="firing"}) or vector(0)', "")], 6),
        ("Service availability", "timeseries", "short", [('max by (http_url) (httpcheck_status{http_status_class="2xx"})', "{{http_url}}")], 12),
        ("Request rate", "timeseries", "reqps", [(f"sum by (service_name) (rate(http_server_duration_count{{{S}}}[$__rate_interval]))", "{{service_name}}")], 12),
        ("Failure rate", "timeseries", "percentunit", [(f'sum by (service_name) (rate(http_server_duration_count{{{S},http_status_code=~"5.."}}[$__rate_interval])) / sum by (service_name) (rate(http_server_duration_count{{{S}}}[$__rate_interval]))', "{{service_name}}")], 12),
        ("p95 latency", "timeseries", "ms", [(p("http_server_duration"), "{{service_name}}")], 12),
        ("CPU", "timeseries", "percent", [("container_cpu_utilization", "{{container_name}}")], 8),
        ("Memory", "timeseries", "bytes", [("container_memory_usage_total", "{{container_name}}")], 8),
        ("Restarts", "timeseries", "short", [("container_restarts", "{{container_name}}")], 8),
        ("Replicas per service", "timeseries", "short", [(f"count by (service_name) (count by (service_name, service_instance_id) (http_server_active_requests{{{S},service_instance_id!=''}}))", "{{service_name}}")], 12),
        ("Deployed revision", "bargauge", "short", [(f"count by (service_name, service_version) (count by (service_name, service_version, service_instance_id) (http_server_active_requests{{{S},service_instance_id!=''}}))", "{{service_name}} revision {{service_version}}")], 12),
    ],
    "2 API and Dependency Performance": [
        ("Slowest operations (p95)", "bargauge", "ms", [(f'topk(12, {p("http_server_duration", "service_name, http_method, http_target").replace("[$__rate_interval]", "[$__range]")})', "{{service_name}} {{http_method}} {{http_target}}")], 12),
        ("Errors by operation", "bargauge", "short", [(f'topk(12, {inc("http_server_duration_count", "service_name, http_target, http_status_code", S + ",http_status_code=~`4..|5..`")})', "{{http_status_code}} {{service_name}} {{http_target}}")], 12),
        ("Database query p95", "timeseries", "ms", [(p("span_duration", "service_name", S + ',span_name=~"SELECT.*|INSERT.*|UPDATE.*"'), "{{service_name}}")], 12),
        ("Database connections", "timeseries", "short", [("sum by (postgresql_database_name) (postgresql_backends)", "{{postgresql_database_name}}")], 12),
        ("Outgoing call p95", "timeseries", "ms", [(p("http_client_duration"), "{{service_name}}")], 12),
        ("Circuit breaker events", "timeseries", "short", [("sum by (target, state) (increase(sh_circuit_events[$__rate_interval])) or vector(0)", "{{target}} {{state}}")], 12),
        ("Failed outgoing calls", "timeseries", "short", [(f'sum by (service_name) (increase(http_client_duration_count{{{S},http_status_code=~"5.."}}[$__rate_interval])) or vector(0)', "{{service_name}}")], 12),
        ("Dependency failures in logs", "timeseries", "short", [("LOKI:sum by (service_name) (count_over_time({service_name=~\".+\"} |~ `dependency.failed|gateway.upstream_failed` [$__interval]))", "{{service_name}}")], 12),
        ("Service map", "nodeGraph", "short", [], 24),
    ],
    "3 Clinical Operations": [
        ("Appointments booked by channel", "piechart", "short", [(inc("sh_appointments_booked", "channel"), "{{channel}}")], 8),
        ("Bookings by department", "bargauge", "short", [(inc("sh_appointments_booked", "department"), "{{department}}")], 8),
        ("No-show rate", "stat", "percentunit", [("(sum(increase(sh_appointments_noshow[$__range])) or vector(0)) / sum(increase(sh_appointments_booked[$__range]))", "")], 8),
        ("OPD wait p95 by department", "timeseries", "ms", [(p("sh_opd_wait_ms", "department", ""), "{{department}}")], 12),
        ("Lab turnaround p95", "timeseries", "ms", [(p("sh_lab_turnaround_ms", "test_group", ""), "{{test_group}}")], 12),
        ("Critical alerts by status", "stat", "short", [(inc("sh_lab_critical_alerts", "status"), "{{status}}")], 8),
        ("Bed occupancy by ward", "bargauge", "percentunit", [("max by (ward) (sh_beds_occupancy_ratio)", "{{ward}}")], 8),
        ("Low stock alerts", "stat", "short", [("sum(increase(sh_pharmacy_stock_low[$__range])) or vector(0)", "")], 4),
        ("Prescriptions", "stat", "short", [("sum(increase(sh_prescriptions_issued[$__range]))", "")], 4),
        ("Invoices by type", "timeseries", "short", [("sum by (type) (sh_invoices_generated)", "{{type}}")], 24),
    ],
    "4 Messaging and Workflow": [
        ("Events without dead-lettering (SLO 99.9%)", "stat", "percentunit", [("1 - (sum(increase(sh_events_dead_lettered[$__range])) or vector(0)) / sum(increase(sh_events_consumed[$__range]))", "")], 8),
        ("Results to EMR within 60 s (SLO 99%)", "stat", "percentunit", [('sum(increase(sh_events_latency_ms_bucket{event_type="LabResultReady",le="10000.0"}[$__range])) / sum(increase(sh_events_latency_ms_count{event_type="LabResultReady"}[$__range]))', "")], 8),
        ("Outbox backlog", "stat", "short", [("sum(sh_events_outbox_backlog)", "")], 8),
        ("Waiting messages per subscription", "timeseries", "short", [('rabbitmq_detailed_queue_messages{queue!~".*dlq"}', "{{queue}}")], 12),
        ("Dead-letter messages", "timeseries", "short", [('rabbitmq_detailed_queue_messages{queue=~".*dlq"}', "{{queue}}")], 12),
        ("Published and consumed", "timeseries", "short", [("sum(rate(sh_events_published[$__rate_interval]))", "published"), ("sum(rate(sh_events_consumed[$__rate_interval]))", "consumed")], 12),
        ("Event latency p95", "timeseries", "ms", [(p("sh_events_latency_ms", "event_type", ""), "{{event_type}}")], 12),
        ("Admission saga progress", "bargauge", "short", [(inc("sh_events_consumed", "event_type, service", 'event_type=~"Patient(Admitted|Discharged)|AdmissionCancelled|InvoiceGenerated"'), "{{event_type}} {{service}}")], 24),
    ],
    "5 Agents and LLM": [
        ("Runs by agent and status", "bargauge", "short", [(inc("sh_agent_runs", "agent, status"), "{{agent}} {{status}}")], 12),
        ("Agent duration p95", "timeseries", "ms", [(p("sh_agent_duration_ms", "agent", ""), "{{agent}}")], 12),
        ("Agent duration p50", "timeseries", "ms", [(p("sh_agent_duration_ms", "agent", "", 0.5), "{{agent}}")], 8),
        ("Guardrail blocks by rule", "bargauge", "short", [(inc("sh_agent_guardrail_blocks", "rule"), "{{rule}}")], 8),
        ("Approvals by outcome", "piechart", "short", [(inc("sh_agent_approvals", "outcome"), "{{outcome}}")], 8),
        ("Approval wait p95", "timeseries", "ms", [(p("sh_agent_approval_wait_ms", "agent", ""), "{{agent}}")], 8),
        ("Tokens by agent", "timeseries", "short", [("sum by (agent) (sh_llm_tokens)", "{{agent}}")], 8),
        ("Estimated cost (USD)", "stat", "currencyUSD", [('sum(increase(sh_llm_tokens{kind="in"}[$__range])) * 2 / 1e6 + sum(increase(sh_llm_tokens{kind="out"}[$__range])) * 8 / 1e6', "")], 8),
        ("Model latency p95", "timeseries", "ms", [(p("sh_llm_latency_ms", "deployment", ""), "{{deployment}}")], 8),
        ("Model errors", "timeseries", "short", [("sum by (code) (increase(sh_llm_errors[$__rate_interval]))", "{{code}}")], 8),
        ("RAG latency p95", "timeseries", "ms", [(p("sh_rag_latency_ms", "job", ""), "retrieval")], 4),
        ("RAG results", "stat", "short", [(inc("sh_rag_queries", "result"), "{{result}}")], 4),
    ],
    "6 Security and Audit": [
        ("Rejected sign-ins and tokens, last 5 minutes", "timeseries", "short", [("sum by (reason) (increase(sh_auth_failures[5m]))", "{{reason}}")], 12),
        ("Forbidden (403) by service", "bargauge", "short", [(inc("sh_auth_failures", "service", 'reason="forbidden"'), "{{service}}")], 12),
        ("Denied access by role", "bargauge", "short", [("LOKI:sum by (user_role) (count_over_time({service_name=~\".+\"} |= `access.denied` [$__range]))", "{{user_role}}")], 8),
        ("Restricted data access by role", "bargauge", "short", [("LOKI:sum by (user_role) (count_over_time({service_name=~\".+\"} |= `audit.record` [$__range]))", "{{user_role}}")], 8),
        ("Audit events by service", "timeseries", "short", [("LOKI:sum by (service_name) (count_over_time({service_name=~\".+\"} |= `audit.record` [$__interval]))", "{{service_name}}")], 8),
        ("Access outside 7:00 to 21:00 IST", "stat", "short", [("LOKI:sum(count_over_time({service_name=~\".+\"} |= `audit.record` | label_format h=`{{ __timestamp__.UTC.Hour }}` | h >= 16 [$__range])) or vector(0)", "")], 6),
        ("Security log", "logs", "short", [("LOKI:{service_name=~\".+\"} |~ `access.denied|auth.failed|auth.login_failed|guardrail`", "")], 18),
    ],
}


def build(title: str, panels: list) -> dict:
    out, x, y = [], 0, 0
    for number, (name, kind, unit, queries, width) in enumerate(panels, 1):
        height = 4 if kind == "stat" else 8
        if x + width > 24:
            x, y = 0, y + 8
        targets = []
        for i, (expr, legend) in enumerate(queries):
            loki = expr.startswith("LOKI:")
            # Loki returns an instant answer as one table, which a bar gauge would reduce to a single bar.
            instant = kind in ("stat", "bargauge", "piechart") and not (loki and kind == "bargauge")
            targets.append({"refId": chr(65 + i), "expr": expr.removeprefix("LOKI:"), "legendFormat": legend or "__auto", "instant": instant,
                            "range": not instant, "queryType": "instant" if instant and loki else "range" if loki else None,
                            "datasource": {"uid": "loki" if loki else "prom"}})
        if kind == "nodeGraph":
            targets = [{"refId": "A", "queryType": "serviceMap", "datasource": {"uid": "tempo"}}]
        source = targets[0]["datasource"]
        options = {"reduceOptions": {"calcs": ["lastNotNull"]}, "legend": {"displayMode": "list", "placement": "bottom"}}
        if kind == "bargauge":
            options |= {"orientation": "horizontal", "displayMode": "basic"}
        if kind == "logs":
            options = {"showTime": True, "wrapLogMessage": True}
        out.append({"id": number, "title": name, "type": kind, "datasource": source, "targets": targets, "options": options,
                    "gridPos": {"x": x, "y": y, "w": width, "h": height if kind != "stat" or width < 24 else 4},
                    "fieldConfig": {"defaults": {"unit": unit, "color": {"mode": "palette-classic" if kind != "stat" else "fixed", "fixedColor": "#b08968"},
                                                 "noValue": ("No data" if unit == "percentunit" else "0") if kind == "stat" else None}, "overrides": []}})
        if kind == "bargauge" and source["uid"] == "loki":
            out[-1]["maxDataPoints"] = 2
        x += width
    variable = {"name": "service", "type": "query", "datasource": {"uid": "prom"}, "includeAll": True, "multi": True, "allValue": ".*",
                "query": "label_values(http_server_duration_count, service_name)", "refresh": 2, "current": {"text": "All", "value": "$__all"}}
    uid = f"sh-{title[0]}"
    return {"uid": uid, "title": title, "tags": ["smart-hospital"], "timezone": "Asia/Kolkata", "refresh": "10s", "schemaVersion": 40,
            "time": {"from": "now-30m", "to": "now"}, "templating": {"list": [variable]}, "panels": out}


if __name__ == "__main__":
    target = Path(__file__).parent / "grafana/dashboards"
    for name, content in BOARDS.items():
        (target / f"{name.lower().replace(' ', '-')}.json").write_text(json.dumps(build(name, content), indent=1) + "\n", "utf-8", newline="\n")
