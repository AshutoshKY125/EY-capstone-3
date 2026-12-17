# ruff: noqa: E501
"""Generates the six Azure Workbooks of guide 7.6. Run after changing a query: python infra/monitoring/build_workbooks.py

The text __WORKSPACE__ and __APPS__ is replaced by monitoring.bicep during deployment.
"""
import json
import uuid
from pathlib import Path

SVC = "| where '*' in ({Service}) or AppRoleName in ({Service})"
REQ = f"AppRequests {SVC} | where Name !has '/health' and Name !has '/ready' and Name !startswith 'a2a.'"


def metric(name: str) -> str:
    return f"AppMetrics | where Name == '{name}'"


def p(key: str) -> str:
    return f"{key} = tostring(Properties.{key})"


# title: [(panel, visualization, query or metric, width in percent)]
BOOKS = {
    "1 Platform and Service Health": [
        ("Service level objectives", "tiles", f"""let r = {REQ};
let b = AppRequests | where AppRoleName == 'appointment-service' and Name == 'POST /v1/appointments';
let a = AppAvailabilityResults | summarize v = round(100.0 * countif(Success) / count(), 2);
union (a | project slo = 'Gateway availability (99.5%)', value = v),
 (b | summarize v = round(100.0 * countif(DurationMs < 800) / count(), 1) | project slo = 'Bookings under 800 ms (95%)', value = v),
 (b | summarize v = round(100.0 * countif(toint(ResultCode) < 500) / count(), 2) | project slo = 'Bookings succeeding (99%)', value = v),
 (r | summarize v = round(100.0 * countif(toint(ResultCode) < 500) / count(), 2) | project slo = 'All requests succeeding', value = v)""", 100),
        ("Availability tests by location", "table", "AppAvailabilityResults | summarize tests = count(), passed_percent = round(100.0 * countif(Success) / count(), 1), average_ms = round(avg(DurationMs)) by Name, Location | order by Name asc", 50),
        ("Request rate per service", "linechart", f"{REQ} | summarize requests = count() by bin(TimeGenerated, {{TimeRange:grain}}), AppRoleName", 50),
        ("Failure rate per service (%)", "linechart", f"{REQ} | summarize failure_rate = 100.0 * countif(toint(ResultCode) >= 500) / count() by bin(TimeGenerated, {{TimeRange:grain}}), AppRoleName", 50),
        ("p95 latency per service (ms)", "linechart", f"{REQ} | summarize p95_ms = percentile(DurationMs, 95) by bin(TimeGenerated, {{TimeRange:grain}}), AppRoleName", 50),
        ("CPU", "metric", "UsageNanoCores", 50), ("Memory", "metric", "WorkingSetBytes", 50),
        ("Replicas", "metric", "Replicas", 50), ("Restarts", "metric", "RestartCount", 50),
        ("Revisions that sent requests", "table", "AppRequests | extend revision = extract('^(.+--[a-z0-9]+)-', 1, AppRoleInstance) | summarize replicas = dcount(AppRoleInstance), last_seen = max(TimeGenerated), requests = count() by AppRoleName, revision | order by AppRoleName asc, last_seen desc", 100),
    ],
    "2 API and Dependency Performance": [
        ("Slowest operations", "table", f"{REQ} | summarize calls = count(), p50_ms = round(percentile(DurationMs, 50)), p95_ms = round(percentile(DurationMs, 95)) by AppRoleName, Name | top 15 by p95_ms desc", 50),
        ("Errors by operation", "table", f"{REQ} | where toint(ResultCode) >= 400 | summarize errors = count() by AppRoleName, Name, ResultCode | top 15 by errors desc", 50),
        ("Error codes in the logs", "barchart", f"AppTraces {SVC} | where isnotempty(tostring(Properties.error_code)) | summarize errors = count() by error_code = tostring(Properties.error_code)", 50),
        ("Database query duration p95 (ms)", "linechart", f"AppDependencies {SVC} | where DependencyType == 'postgresql' | summarize p95_ms = percentile(DurationMs, 95) by bin(TimeGenerated, {{TimeRange:grain}}), AppRoleName", 50),
        ("Outgoing calls: p95 and failures", "table", f"AppDependencies {SVC} | where DependencyType == 'HTTP' | summarize calls = count(), failed = countif(Success == false), p95_ms = round(percentile(DurationMs, 95)) by AppRoleName, Target | order by failed desc, calls desc | take 20", 50),
        ("Circuit breaker events", "table", f"{metric('sh.circuit.events')} | summarize events = sum(Sum) by {p('target')}, {p('state')}, AppRoleName", 50),
        ("Dependencies between services", "table", f"AppDependencies {SVC} | join kind=inner (AppRequests | project OperationId, ParentId, called = AppRoleName) on OperationId, $left.Id == $right.ParentId | summarize calls = count(), p95_ms = round(percentile(DurationMs, 95)), failed = countif(Success == false) by caller = AppRoleName, called | order by calls desc", 100),
    ],
    "3 Clinical Operations": [
        ("Appointments booked by channel", "piechart", f"{metric('sh.appointments.booked')} | summarize booked = sum(Sum) by {p('channel')}", 33),
        ("Bookings by department", "barchart", f"{metric('sh.appointments.booked')} | summarize booked = sum(Sum) by {p('department')}", 33),
        ("No-show rate (%)", "table", f"let n = toscalar({metric('sh.appointments.noshow')} | summarize coalesce(sum(Sum), 0.0)); {metric('sh.appointments.booked')} | summarize booked = sum(Sum) | extend no_shows = n, no_show_percent = round(100.0 * n / booked, 2)", 33),
        ("Outpatient wait by department (minutes)", "table", f"{metric('sh.opd.wait_ms')} | summarize visits = sum(ItemCount), average_minutes = round(sum(Sum) / sum(ItemCount) / 60000, 2), longest_minutes = round(max(Max) / 60000, 2) by {p('department')}", 50),
        ("Lab turnaround (seconds)", "table", f"{metric('sh.lab.turnaround_ms')} | summarize results = sum(ItemCount), average_s = round(sum(Sum) / sum(ItemCount) / 1000, 1), longest_s = round(max(Max) / 1000, 1) by {p('test_group')}", 50),
        ("Critical alerts by status", "barchart", f"{metric('sh.lab.critical_alerts')} | summarize alerts = sum(Sum) by {p('status')}", 33),
        ("Bed occupancy by ward (%)", "barchart", f"{metric('sh.beds.occupancy_ratio')} | summarize arg_max(TimeGenerated, Max) by {p('ward')} | project ward, occupied_percent = round(100 * Max, 1)", 33),
        ("Stock alerts and prescriptions", "barchart", "AppMetrics | where Name in ('sh.pharmacy.stock_low', 'sh.prescriptions.issued', 'sh.invoices.generated') | summarize total = sum(Sum) by Name", 33),
    ],
    "4 Messaging and Workflow": [
        ("Events processed without dead-lettering (SLO 99.9%)", "tiles", f"let d = toscalar({metric('sh.events.dead_lettered')} | summarize coalesce(sum(Sum), 0.0)); {metric('sh.events.consumed')} | summarize c = sum(Sum) | project slo = 'Without dead-lettering (%)', value = round(100 * (1 - d / (c + d)), 3)", 33),
        ("Published and consumed", "linechart", "AppMetrics | where Name in ('sh.events.published', 'sh.events.consumed') | summarize events = sum(Sum) by bin(TimeGenerated, {TimeRange:grain}), Name", 66),
        ("Messages waiting per subscription", "table", f"{metric('rabbitmq_detailed_queue_messages')} | summarize arg_max(TimeGenerated, Max), highest = max(Max) by {p('queue')} | where queue !endswith 'dlq' | project queue, now = Max, highest | order by highest desc", 50),
        ("Dead-letter messages", "table", f"{metric('rabbitmq_detailed_queue_messages')} | summarize arg_max(TimeGenerated, Max) by {p('queue')} | where queue endswith 'dlq' | project queue, messages = Max | order by messages desc", 50),
        ("Event latency from publish to effect (ms)", "table", f"{metric('sh.events.latency_ms')} | summarize events = sum(ItemCount), average_ms = round(sum(Sum) / sum(ItemCount)), longest_ms = round(max(Max)) by {p('event_type')} | order by longest_ms desc", 50),
        ("Outbox backlog", "linechart", f"{metric('sh.events.outbox_backlog')} | summarize waiting = max(Max) by bin(TimeGenerated, {{TimeRange:grain}}), {p('service')}", 50),
        ("Admission saga progress", "barchart", f"{metric('sh.events.consumed')} | where tostring(Properties.event_type) in ('PatientAdmitted', 'PatientDischarged', 'AdmissionCancelled', 'InvoiceGenerated') | summarize events = sum(Sum) by step = strcat(tostring(Properties.event_type), ' / ', tostring(Properties.service))", 100),
    ],
    "5 Agents and LLM": [
        ("Runs by agent and status", "barchart", f"{metric('sh.agent.runs')} | summarize runs = sum(Sum) by run = strcat(tostring(Properties.agent), ' ', tostring(Properties.status))", 50),
        ("Duration p50 and p95 (ms)", "table", "AppDependencies | where Name == 'agent.run' | summarize runs = count(), p50_ms = round(percentile(DurationMs, 50)), p95_ms = round(percentile(DurationMs, 95)) by agent = tostring(Properties.agent)", 50),
        ("Guardrail blocks by rule", "barchart", f"{metric('sh.agent.guardrail_blocks')} | summarize blocks = sum(Sum) by {p('rule')}", 33),
        ("Approvals by outcome", "barchart", f"{metric('sh.agent.approvals')} | summarize approvals = sum(Sum) by {p('outcome')}", 33),
        ("Approval wait (seconds)", "table", f"{metric('sh.agent.approval_wait_ms')} | summarize decisions = sum(ItemCount), average_s = round(sum(Sum) / sum(ItemCount) / 1000, 1), longest_s = round(max(Max) / 1000, 1) by {p('agent')}", 33),
        ("Tokens and cost per agent and day (USD, list price)", "table", f"{metric('sh.llm.tokens')} | summarize tokens_in = sumif(Sum, tostring(Properties.kind) == 'in'), tokens_out = sumif(Sum, tostring(Properties.kind) == 'out') by {p('agent')}, day = startofday(TimeGenerated) | extend cost_usd = round(tokens_in * 2 / 1e6 + tokens_out * 8 / 1e6, 4) | order by cost_usd desc", 50),
        ("Model latency and errors", "table", "AppDependencies | where Name == 'llm.call' | summarize calls = count(), p50_ms = round(percentile(DurationMs, 50)), p95_ms = round(percentile(DurationMs, 95)), failed = countif(Success == false) by agent = tostring(Properties.agent)", 50),
        ("Model errors by code (429 is throttling)", "table", f"{metric('sh.llm.errors')} | summarize errors = sum(Sum) by {p('code')}", 33),
        ("Retrieval latency (ms)", "table", "AppDependencies | where Name == 'rag.retrieve' | summarize searches = count(), p50_ms = round(percentile(DurationMs, 50)), p95_ms = round(percentile(DurationMs, 95))", 33),
        ("Retrieval results", "table", f"{metric('sh.rag.queries')} | summarize searches = sum(Sum) by {p('result')}", 33),
    ],
    "6 Security and Audit": [
        ("Failed sign-ins and token errors", "linechart", f"{metric('sh.auth.failures')} | summarize failures = sum(Sum) by bin(TimeGenerated, {{TimeRange:grain}}), {p('reason')}", 50),
        ("Forbidden (403) by role and service", "table", f"AppTraces {SVC} | where Message has 'access.denied' | summarize attempts = count() by user_role = tostring(Properties.user_role), AppRoleName | order by attempts desc", 50),
        ("Access to restricted records by role", "barchart", "AppTraces | where Message == 'audit.record' | summarize records = count() by user_role = tostring(Properties.user_role)", 33),
        ("Access outside 7:00 to 21:00 IST, by role", "table", "AppTraces | where Message == 'audit.record' | extend h = hourofday(TimeGenerated + 330m) | where h < 7 or h >= 21 | summarize records = count() by user_role = tostring(Properties.user_role)", 33),
        ("Unusual volume: highest minute against the average, by role", "table", "AppTraces | where Message == 'audit.record' | summarize n = count() by user_role = tostring(Properties.user_role), bin(TimeGenerated, 1m) | summarize average = round(avg(n), 1), highest = max(n) by user_role | extend times_average = round(highest / average, 1) | order by times_average desc", 33),
        ("Audit event volume by service", "linechart", f"AppTraces {SVC} | where Message == 'audit.record' | summarize events = count() by bin(TimeGenerated, {{TimeRange:grain}}), AppRoleName", 50),
        ("Latest security events", "table", "AppTraces | where Message in ('access.denied', 'auth.failed', 'auth.login_failed') or Message startswith 'guardrail' | project TimeGenerated, AppRoleName, event = Message, user_role = tostring(Properties.user_role), reason = tostring(Properties.reason), correlation_id = tostring(Properties.correlation_id) | top 30 by TimeGenerated desc", 50),
    ],
}


def parameters() -> dict:
    return {"type": 9, "name": "parameters", "content": {"version": "KqlParameterItem/1.0", "style": "pills", "crossComponentResources": ["__WORKSPACE__"],
            "queryType": 0, "resourceType": "microsoft.operationalinsights/workspaces", "parameters": [
        {"id": str(uuid.uuid5(uuid.NAMESPACE_DNS, "time")), "version": "KqlParameterItem/1.0", "name": "TimeRange", "label": "Time range", "type": 4,
         "isRequired": True, "value": {"durationMs": 14400000},
         "typeSettings": {"selectableValues": [{"durationMs": m * 60000} for m in (30, 60, 240, 720, 1440, 4320, 10080)], "allowCustom": True}},
        {"id": str(uuid.uuid5(uuid.NAMESPACE_DNS, "service")), "version": "KqlParameterItem/1.0", "name": "Service", "type": 2, "isRequired": True,
         "multiSelect": True, "quote": "'", "delimiter": ",", "query": "AppRequests | distinct AppRoleName | order by AppRoleName asc",
         "crossComponentResources": ["__WORKSPACE__"], "value": ["value::all"], "timeContextFromParameter": "TimeRange",
         "typeSettings": {"additionalResourceOptions": ["value::all"], "selectAllValue": "*", "showDefault": False},
         "queryType": 0, "resourceType": "microsoft.operationalinsights/workspaces"}]}}


def panel(title: str, kind: str, query: str, width: int) -> dict:
    if kind == "metric":
        name = f"microsoft.app/containerapps--{query}"
        return {"type": 10, "name": title, "customWidth": str(width), "content": {
            "chartId": str(uuid.uuid5(uuid.NAMESPACE_DNS, title)), "version": "MetricsItem/2.0", "size": 0, "chartType": 2, "title": title,
            "resourceType": "microsoft.app/containerapps", "metricScope": 0, "resourceIds": ["__APPS__"], "timeContextFromParameter": "TimeRange",
            "metrics": [{"namespace": "microsoft.app/containerapps", "metric": name, "aggregation": 3}]}}
    content = {"version": "KqlItem/1.0", "query": query, "size": 1 if kind == "table" else 0, "title": title, "timeContextFromParameter": "TimeRange",
               "queryType": 0, "resourceType": "microsoft.operationalinsights/workspaces", "crossComponentResources": ["__WORKSPACE__"], "visualization": kind}
    if kind == "tiles":
        content |= {"size": 4, "tileSettings": {"titleContent": {"columnMatch": "slo", "formatter": 1}, "showBorder": True, "leftContent": {
            "columnMatch": "value", "formatter": 12, "formatOptions": {"palette": "none"}, "numberFormat": {"unit": 1, "options": {"style": "decimal", "maximumFractionDigits": 2}}}}}
    return {"type": 3, "name": title, "customWidth": str(width), "content": content}


if __name__ == "__main__":
    for name, panels in BOOKS.items():
        book = {"version": "Notebook/1.0", "items": [{"type": 1, "name": "title", "content": {"json": f"## Smart Hospital: {name}"}}, parameters(),
                *(panel(*x) for x in panels)], "$schema": "https://github.com/Microsoft/Application-Insights-Workbooks/blob/master/schema/workbook.json"}
        (Path(__file__).parent / f"workbooks/{name[0]}.json").write_text(json.dumps(book, indent=1) + "\n", "utf-8", newline="\n")
