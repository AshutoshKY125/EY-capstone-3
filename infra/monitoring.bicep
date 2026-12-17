// Azure monitoring of guide 7.6 to 7.8: workbooks, alert rules, availability tests and the query pack.
// Deploy after apps.bicep.
targetScope = 'resourceGroup'

param location string = 'eastus2'
param suffix string = 'ashu-capstone3'
@description('Public addresses, from the outputs of apps.bicep.')
param gatewayUrl string
param webUrl string

var tags = { project: 'ashu-capstone3', data: 'synthetic' }
var apps = concat(['gateway', 'web', 'mcp', 'agents', 'concierge', 'triage', 'clinical-docs', 'lab-results', 'pharmacy-safety', 'billing-insurance', 'operations'],
  ['identity', 'patient', 'doctor-staff', 'appointment', 'emr', 'lab', 'pharmacy', 'billing', 'bed-ward', 'notification'])
var appIds = join(map(apps, a => resourceId('Microsoft.App/containerApps', '${suffix}-${a}')), '", "')

resource workspace 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = { name: 'log-${suffix}' }
resource insights 'Microsoft.Insights/components@2020-02-02' existing = { name: 'appi-${suffix}' }
resource actions 'Microsoft.Insights/actionGroups@2023-01-01' existing = { name: 'ag-${suffix}' }
resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' existing = { name: 'pg-${suffix}' }

// ---- workbooks ---------------------------------------------------------------------------------------------

var books = [
  { name: '1 Platform and Service Health', data: loadTextContent('monitoring/workbooks/1.json') }
  { name: '2 API and Dependency Performance', data: loadTextContent('monitoring/workbooks/2.json') }
  { name: '3 Clinical Operations', data: loadTextContent('monitoring/workbooks/3.json') }
  { name: '4 Messaging and Workflow', data: loadTextContent('monitoring/workbooks/4.json') }
  { name: '5 Agents and LLM', data: loadTextContent('monitoring/workbooks/5.json') }
  { name: '6 Security and Audit', data: loadTextContent('monitoring/workbooks/6.json') }
]

resource workbooks 'Microsoft.Insights/workbooks@2023-06-01' = [for b in books: {
  name: guid(resourceGroup().id, suffix, b.name)
  location: location
  tags: tags
  kind: 'shared'
  properties: {
    displayName: 'Ashu Capstone3 - ${b.name}'
    category: 'workbook'
    sourceId: toLower(insights.id)
    serializedData: replace(replace(b.data, '__WORKSPACE__', workspace.id), '__APPS__', appIds)
  }
}]

// ---- availability tests ------------------------------------------------------------------------------------

var tests = [
  { name: 'gateway-ready', url: '${gatewayUrl}/ready' }
  { name: 'web-page', url: '${webUrl}/' }
]

resource availability 'Microsoft.Insights/webtests@2022-06-15' = [for t in tests: {
  name: 'test-${t.name}-${suffix}'
  location: location
  tags: union(tags, { 'hidden-link:${insights.id}': 'Resource' })
  kind: 'standard'
  properties: {
    SyntheticMonitorId: 'test-${t.name}-${suffix}'
    Name: t.name
    Enabled: true
    Frequency: 300
    Timeout: 30
    Kind: 'standard'
    RetryEnabled: true
    Locations: [{ Id: 'us-va-ash-azr' }, { Id: 'emea-nl-ams-azr' }, { Id: 'apac-sg-sin-azr' }]
    Request: { RequestUrl: t.url, HttpVerb: 'GET', ParseDependentRequests: false }
    ValidationRules: { ExpectedHttpStatusCode: 200, SSLCheck: true, SSLCertRemainingLifetimeCheck: 7 }
  }
}]

resource serviceDown 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'alert-service-down-${suffix}'
  location: 'global'
  tags: tags
  properties: {
    description: 'The availability test of the gateway fails from two locations. Runbook: servicedown'
    severity: 1
    enabled: true
    scopes: [availability[0].id, insights.id]
    evaluationFrequency: 'PT1M'
    windowSize: 'PT5M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.WebtestLocationAvailabilityCriteria'
      webTestId: availability[0].id
      componentId: insights.id
      failedLocationCount: 2
    }
    actions: [{ actionGroupId: actions.id }]
  }
}

resource databasePressure 'Microsoft.Insights/metricAlerts@2018-03-01' = {
  name: 'alert-database-pressure-${suffix}'
  location: 'global'
  tags: tags
  properties: {
    description: 'PostgreSQL uses more than 85 percent of its processor. Runbook: databasepressure'
    severity: 3
    enabled: true
    scopes: [postgres.id]
    evaluationFrequency: 'PT1M'
    windowSize: 'PT5M'
    criteria: {
      'odata.type': 'Microsoft.Azure.Monitor.SingleResourceMultipleMetricCriteria'
      allOf: [{ name: 'cpu', criterionType: 'StaticThresholdCriterion', metricName: 'cpu_percent', operator: 'GreaterThan', threshold: 85, timeAggregation: 'Average' }]
    }
    actions: [{ actionGroupId: actions.id }]
  }
}

// ---- log alerts: each query returns a row when the condition is true ------------------------------------------

var rules = [
  { name: 'high-failure-rate', severity: 2, window: 'PT5M', text: 'More than 5 percent of requests fail on a service'
    query: 'AppRequests | summarize total = count(), failed = countif(toint(ResultCode) >= 500) by AppRoleName | where total > 10 and failed > 0.05 * total' }
  { name: 'booking-latency', severity: 3, window: 'PT10M', text: 'p95 of POST /appointments is above 800 ms'
    query: 'AppRequests | where AppRoleName == "appointment-service" and Name == "POST /v1/appointments" | summarize p95 = percentile(DurationMs, 95), calls = count() | where calls > 5 and p95 > 800' }
  { name: 'dead-letter-messages', severity: 2, window: 'PT10M', text: 'An event was dead-lettered'
    query: 'AppMetrics | where Name == "sh.events.dead_lettered" | summarize dead = sum(Sum) by service = tostring(Properties.service) | where dead > 0' }
  { name: 'event-backlog', severity: 2, window: 'PT5M', text: 'Messages wait on the lab or prescription topics'
    query: 'AppMetrics | where Name == "rabbitmq_detailed_queue_messages" | extend queue = tostring(Properties.queue) | where (queue startswith "lab-events" or queue startswith "emr-events") and queue !endswith "dlq" | summarize lowest = min(Min) by queue | where lowest > 0' }
  { name: 'critical-lab-alert-late', severity: 1, window: 'PT5M', text: 'A critical lab value was not acknowledged in time'
    query: 'AppMetrics | where Name == "sh.lab.critical_alerts" and tostring(Properties.status) == "late" | summarize late = sum(Sum) | where late > 0' }
  { name: 'container-instability', severity: 2, window: 'PT15M', text: 'A container restarted more than three times'
    query: 'union isfuzzy=true (datatable(TimeGenerated: datetime, ContainerAppName_s: string, Reason_s: string)[]), ContainerAppSystemLogs_CL | where ContainerAppName_s startswith "${suffix}" and Reason_s in ("ContainerTerminated", "ContainerBackOff", "Error") | summarize restarts = count() by ContainerAppName_s | where restarts > 3' }
  { name: 'llm-throttling', severity: 3, window: 'PT10M', text: 'More than 10 percent of model calls fail'
    query: 'AppDependencies | where Name == "llm.call" | summarize calls = count(), failed = countif(Success == false) | where calls > 5 and failed > 0.1 * calls' }
  { name: 'guardrail-spike', severity: 3, window: 'PT5M', text: 'More than 15 guardrail blocks in 5 minutes'
    query: 'AppMetrics | where Name == "sh.agent.guardrail_blocks" | summarize blocks = sum(Sum) | where blocks > 15' }
  { name: 'suspicious-access', severity: 2, window: 'PT5M', text: 'More than 10 rejected requests in 5 minutes'
    query: 'AppMetrics | where Name == "sh.auth.failures" | summarize failures = sum(Sum) by reason = tostring(Properties.reason) | where failures > 10' }
  { name: 'token-budget', severity: 3, window: 'P1D', text: 'An agent used 80 percent of its 400,000 daily tokens'
    query: 'AppMetrics | where Name == "sh.llm.tokens" | summarize tokens = sum(Sum) by agent = tostring(Properties.agent) | where tokens > 320000' }
]

resource logAlerts 'Microsoft.Insights/scheduledQueryRules@2023-03-15-preview' = [for r in rules: {
  name: 'alert-${r.name}-${suffix}'
  location: location
  tags: tags
  kind: 'LogAlert'
  properties: {
    displayName: '${r.name} (${suffix})'
    description: '${r.text}. Runbook: ${replace(r.name, '-', '')}'
    severity: r.severity
    enabled: true
    scopes: [workspace.id]
    evaluationFrequency: r.window == 'P1D' ? 'PT1H' : 'PT5M'
    windowSize: r.window
    criteria: {
      allOf: [{ query: r.query, timeAggregation: 'Count', operator: 'GreaterThan', threshold: 0, failingPeriods: { numberOfEvaluationPeriods: 1, minFailingPeriodsToAlert: 1 } }]
    }
    autoMitigate: true
    skipQueryValidation: true
    actions: { actionGroups: [actions.id] }
  }
}]

// ---- query pack: the guide's reference queries (1 to 6) and the project's own (7 to 12) -------------------------

resource pack 'Microsoft.OperationalInsights/queryPacks@2019-09-01' = {
  name: 'qp-${suffix}'
  location: location
  tags: tags
  properties: {}
}

var queries = [
  { n: '01 Failure rate per service', q: 'AppRequests | where TimeGenerated > ago(24h) | summarize total = count(), failed = countif(toint(ResultCode) >= 500) by bin(TimeGenerated, 15m), AppRoleName | extend failure_rate = todouble(failed) / total | project TimeGenerated, AppRoleName, failure_rate | render timechart' }
  { n: '02 p95 latency by operation', q: 'AppRequests | where TimeGenerated > ago(6h) | summarize p95_ms = percentile(DurationMs, 95), calls = count() by AppRoleName, Name | top 15 by p95_ms desc' }
  { n: '03 One business flow across services', q: 'AppTraces | where tostring(Properties.correlation_id) == "c-8841" | project TimeGenerated, AppRoleName, SeverityLevel, Message | order by TimeGenerated asc' }
  { n: '04 Agent runs, blocks and approvals', q: 'AppMetrics | where Name in ("sh.agent.runs", "sh.agent.guardrail_blocks", "sh.agent.approvals") | summarize total = sum(Sum) by Name, agent = tostring(Properties.agent), bin(TimeGenerated, 1h)' }
  { n: '05 Forbidden access attempts by role', q: 'AppTraces | where Message has "access.denied" and TimeGenerated > ago(24h) | summarize attempts = count() by tostring(Properties.user_role), AppRoleName | order by attempts desc' }
  { n: '06 Dead-letter messages', q: 'AppMetrics | where Name == "rabbitmq_detailed_queue_messages" and tostring(Properties.queue) endswith "dlq" | summarize max_dead = max(Max) by bin(TimeGenerated, 5m), queue = tostring(Properties.queue)' }
  { n: '07 Slowest endpoints today', q: 'AppRequests | where TimeGenerated > startofday(now()) | summarize average_ms = avg(DurationMs), calls = count() by AppRoleName, Name | top 5 by average_ms desc' }
  { n: '08 Admission saga progress', q: 'AppMetrics | where Name == "sh.events.consumed" and tostring(Properties.event_type) in ("PatientAdmitted", "PatientDischarged", "InvoiceGenerated") | summarize events = sum(Sum) by tostring(Properties.event_type), tostring(Properties.service)' }
  { n: '09 Slowest human approvals', q: 'AppMetrics | where Name == "sh.agent.approval_wait_ms" | summarize longest_s = max(Max) / 1000, decisions = sum(ItemCount) by agent = tostring(Properties.agent)' }
  { n: '10 Cost per agent today (USD)', q: 'AppMetrics | where Name == "sh.llm.tokens" and TimeGenerated > startofday(now()) | summarize i = sumif(Sum, tostring(Properties.kind) == "in"), o = sumif(Sum, tostring(Properties.kind) == "out") by agent = tostring(Properties.agent) | extend usd = i * 2 / 1e6 + o * 8 / 1e6' }
  { n: '11 All errors of one trace', q: 'AppTraces | where OperationId == "<id>" and SeverityLevel >= 3 | project TimeGenerated, AppRoleName, Message, Properties' }
  { n: '12 Tool calls that failed', q: 'AppTraces | where Message == "tool.call" and tostring(Properties.status) == "failed" | summarize failures = count() by tool = tostring(Properties.target), AppRoleName' }
]

resource packQueries 'Microsoft.OperationalInsights/queryPacks/queries@2019-09-01' = [for q in queries: {
  parent: pack
  name: guid(pack.id, q.n)
  properties: { displayName: q.n, body: q.q, related: { categories: ['monitor'] } }
}]
