// Container Apps for every service and agent, plus the database jobs. Needs foundation.bicep first.
targetScope = 'resourceGroup'

param location string = 'eastus2'
param suffix string = 'ashu-capstone3'
@description('Git commit id of the images to run.')
param imageTag string
param vaultName string = 'kv-${suffix}-r2'
param foundryEndpoint string = 'https://foundry-${suffix}.openai.azure.com/'
param foundryProject string = 'https://foundry-${suffix}.services.ai.azure.com/api/projects/proj-${suffix}'
param chatDeployment string = 'gpt-4.1'
param embedDeployment string = 'text-embedding-3-small'
@description('True once Microsoft.ServiceBus is registered and the namespace exists. False runs a private RabbitMQ container.')
param useServiceBus bool = false

var tags = { project: 'ashu-capstone3', data: 'synthetic' }
var prefix = suffix
var services = ['identity', 'patient', 'doctor-staff', 'appointment', 'emr', 'lab', 'pharmacy', 'billing', 'bed-ward', 'notification']
var agents = ['concierge', 'triage', 'clinical-docs', 'lab-results', 'pharmacy-safety', 'billing-insurance', 'operations']
var databases = concat(services, ['agents'])

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = { name: 'acr${replace(suffix, '-', '')}' }
resource cae 'Microsoft.App/managedEnvironments@2024-03-01' existing = { name: 'cae-${suffix}' }
resource vault 'Microsoft.KeyVault/vaults@2023-07-01' existing = { name: vaultName }
resource search 'Microsoft.Search/searchServices@2023-11-01' existing = { name: 'srch-${suffix}' }
resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' existing = { name: 'st${replace(suffix, '-', '')}' }
resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' existing = { name: 'pg-${suffix}' }

var workloads = concat(services, ['gateway', 'web', 'mcp', 'agents', 'dbadmin', 'otel'], map(agents, a => 'agent-${a}'))
resource ids 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = [for w in workloads: {
  name: 'id-${w}-${suffix}'
}]

var dbadminId = resourceId('Microsoft.ManagedIdentity/userAssignedIdentities', 'id-dbadmin-${suffix}')

func envName(name string) string => toUpper(replace(name, '-', '_'))
var serviceUrls = [for s in concat(services, ['agents']): { name: '${envName(s)}_URL', value: 'http://${prefix}-${s}' }]
var agentUrls = [for a in agents: { name: 'A2A_${envName(a)}_URL', value: 'http://${prefix}-${a}' }]
var identityEnv = [
  { name: 'JWT_PUBLIC_KEY_URL', value: 'http://${prefix}-identity/.well-known/jwks.json' }
  { name: 'LOG_LEVEL', value: 'INFO' }
  { name: 'OTEL_EXPORTER_OTLP_ENDPOINT', value: 'http://${prefix}-otel' }
  { name: 'OTEL_EXPORTER_OTLP_METRICS_TEMPORALITY_PREFERENCE', value: 'delta' } // Azure Monitor adds values up
]
var brokerEnv = useServiceBus
  ? [{ name: 'SERVICEBUS_NAMESPACE', value: 'sb-${suffix}.servicebus.windows.net' }]
  : [{ name: 'BROKER_URL', secretRef: 'broker-url' }]
var sharedSecrets = concat(['service-client-secret', 'patient-ref-hmac-key'], useServiceBus ? [] : ['broker-url'])
var sharedSecretEnv = [
  { name: 'SERVICE_CLIENT_SECRET', secretRef: 'service-client-secret' }
  { name: 'PATIENT_REF_HMAC_KEY', secretRef: 'patient-ref-hmac-key' }
]
var modelEnv = [
  { name: 'AOAI_ENDPOINT', value: foundryEndpoint }
  { name: 'CHAT_DEPLOYMENT', value: chatDeployment }
  { name: 'EMBED_DEPLOYMENT', value: embedDeployment }
  { name: 'SEARCH_ENDPOINT', value: 'https://${search.name}.search.windows.net' }
  { name: 'MCP_URL', value: 'http://${prefix}-mcp' }
  { name: 'FOUNDRY_PROJECT_ENDPOINT', value: foundryProject }
]
var extraSecrets = {
  identity: ['jwt-private-key-b64', 'demo-password']
  patient: ['field-encryption-key']
}
var extraEnv = {
  identity: [{ name: 'JWT_PRIVATE_KEY_B64', secretRef: 'jwt-private-key-b64' }, { name: 'DEMO_PASSWORD', secretRef: 'demo-password' }]
  patient: [{ name: 'FIELD_ENCRYPTION_KEY', secretRef: 'field-encryption-key' }]
  billing: [{ name: 'BLOB_ACCOUNT_URL', value: storage.properties.primaryEndpoints.blob }]
}

module serviceApps 'modules/app.bicep' = [for (s, i) in services: {
  name: 'app-${s}-${suffix}'
  params: {
    name: '${prefix}-${s}'
    location: location
    tags: tags
    environmentId: cae.id
    registry: acr.properties.loginServer
    image: '${acr.properties.loginServer}/${s}:${imageTag}'
    identityId: ids[i].id
    clientId: ids[i].properties.clientId
    vaultUri: vault.properties.vaultUri
    secretNames: concat(sharedSecrets, ['${s}-database-url'], extraSecrets[?s] ?? [])
    // Event consumers and the outbox relay run inside each service, so one replica always stays up.
    maxReplicas: s == 'appointment' ? 5 : 3
    env: concat(identityEnv, serviceUrls, brokerEnv, sharedSecretEnv, extraEnv[?s] ?? [], [
      { name: 'SERVICE_NAME', value: '${s}-service' }
      { name: 'DATABASE_URL', secretRef: '${s}-database-url' }
      { name: 'DB_POOL_SIZE', value: '6' }
    ])
  }
  dependsOn: [broker]
}]

module gateway 'modules/app.bicep' = {
  name: 'app-gateway-${suffix}'
  params: {
    name: '${prefix}-gateway'
    location: location
    tags: tags
    environmentId: cae.id
    registry: acr.properties.loginServer
    image: '${acr.properties.loginServer}/gateway:${imageTag}'
    identityId: ids[indexOf(workloads, 'gateway')].id
    clientId: ids[indexOf(workloads, 'gateway')].properties.clientId
    vaultUri: vault.properties.vaultUri
    secretNames: ['patient-ref-hmac-key']
    external: true
    maxReplicas: 5
    env: concat(identityEnv, serviceUrls, [
      { name: 'SERVICE_NAME', value: 'api-gateway' }
      { name: 'PATIENT_REF_HMAC_KEY', secretRef: 'patient-ref-hmac-key' }
      { name: 'LOGIN_LIMIT_PER_MINUTE', value: '120' }
    ])
  }
}

module web 'modules/app.bicep' = {
  name: 'app-web-${suffix}'
  params: {
    name: '${prefix}-web'
    location: location
    tags: tags
    environmentId: cae.id
    registry: acr.properties.loginServer
    image: '${acr.properties.loginServer}/web:${imageTag}'
    identityId: ids[indexOf(workloads, 'web')].id
    clientId: ids[indexOf(workloads, 'web')].properties.clientId
    vaultUri: vault.properties.vaultUri
    external: true
    port: 8080
    livenessPath: '/healthz'
    readinessPath: '/healthz'
    env: [{ name: 'GATEWAY_URL', value: 'https://${gateway.outputs.fqdn}' }]
  }
}

module mcp 'modules/app.bicep' = {
  name: 'app-mcp-${suffix}'
  params: {
    name: '${prefix}-mcp'
    location: location
    tags: tags
    environmentId: cae.id
    registry: acr.properties.loginServer
    image: '${acr.properties.loginServer}/agents:${imageTag}'
    identityId: ids[indexOf(workloads, 'mcp')].id
    clientId: ids[indexOf(workloads, 'mcp')].properties.clientId
    vaultUri: vault.properties.vaultUri
    secretNames: ['service-client-secret', 'patient-ref-hmac-key']
    env: concat(identityEnv, serviceUrls, sharedSecretEnv, [
      { name: 'SERVICE_NAME', value: 'mcp-server' }
      { name: 'START', value: 'agents.mcp_servers.main' }
    ])
  }
}

module orchestrator 'modules/app.bicep' = {
  name: 'app-agents-${suffix}'
  params: {
    name: '${prefix}-agents'
    location: location
    tags: tags
    environmentId: cae.id
    registry: acr.properties.loginServer
    image: '${acr.properties.loginServer}/agents:${imageTag}'
    identityId: ids[indexOf(workloads, 'agents')].id
    clientId: ids[indexOf(workloads, 'agents')].properties.clientId
    vaultUri: vault.properties.vaultUri
    secretNames: concat(sharedSecrets, ['agents-database-url'])
    env: concat(identityEnv, serviceUrls, agentUrls, brokerEnv, sharedSecretEnv, modelEnv, [
      { name: 'SERVICE_NAME', value: 'agents-service' }
      { name: 'START', value: 'agents.orchestrator.main' }
      { name: 'DATABASE_URL', secretRef: 'agents-database-url' }
      { name: 'DB_POOL_SIZE', value: '6' }
    ])
  }
  dependsOn: [broker]
}

module agentApps 'modules/app.bicep' = [for a in agents: {
  name: 'app-${a}-${suffix}'
  params: {
    name: '${prefix}-${a}'
    location: location
    tags: tags
    environmentId: cae.id
    registry: acr.properties.loginServer
    image: '${acr.properties.loginServer}/agents:${imageTag}'
    identityId: ids[indexOf(workloads, 'agent-${a}')].id
    clientId: ids[indexOf(workloads, 'agent-${a}')].properties.clientId
    vaultUri: vault.properties.vaultUri
    secretNames: ['service-client-secret', 'patient-ref-hmac-key']
    concurrency: 10
    env: concat(identityEnv, sharedSecretEnv, modelEnv, [
      { name: 'SERVICE_NAME', value: '${a}-agent' }
      { name: 'AGENT_NAME', value: replace(a, '-', '_') }
      { name: 'A2A_PUBLIC_URL', value: 'http://${prefix}-${a}/' }
    ])
  }
}]

// Receives the telemetry of every app and sends it to Application Insights.
resource collector 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-otel'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${ids[indexOf(workloads, 'otel')].id}': {} } }
  properties: {
    environmentId: cae.id
    configuration: {
      ingress: { external: false, transport: 'http', targetPort: 4318, allowInsecure: true }
      secrets: [{ name: 'connection', keyVaultUrl: '${vault.properties.vaultUri}secrets/appinsights-connection', identity: ids[indexOf(workloads, 'otel')].id }]
    }
    template: {
      containers: [{
        name: 'collector'
        image: 'docker.io/otel/opentelemetry-collector-contrib:0.120.0'
        args: ['--config=env:COLLECTOR_CONFIG']
        resources: { cpu: json('0.5'), memory: '1Gi' }
        env: [
          { name: 'COLLECTOR_CONFIG', value: loadTextContent('azure/otel-collector.yaml') }
          { name: 'CONNECTION', secretRef: 'connection' }
          { name: 'BROKER_METRICS', value: '${prefix}-broker:15692' }
        ]
      }]
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
}

// Stand-in for Service Bus. It has no durable disk, so messages in its queues are lost if it restarts.
resource broker 'Microsoft.App/containerApps@2024-03-01' = if (!useServiceBus) {
  name: '${prefix}-broker'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${ids[indexOf(workloads, 'dbadmin')].id}': {} } }
  properties: {
    environmentId: cae.id
    configuration: {
      ingress: {
        external: false, transport: 'tcp', targetPort: 5672, exposedPort: 5672
        additionalPortMappings: [{ external: false, targetPort: 15692, exposedPort: 15692 }] // queue metrics for the collector
      }
      secrets: [{ name: 'password', keyVaultUrl: '${vault.properties.vaultUri}secrets/broker-password', identity: ids[indexOf(workloads, 'dbadmin')].id }]
    }
    template: {
      containers: [{
        name: 'broker'
        image: 'docker.io/library/rabbitmq:3-management-alpine'
        resources: { cpu: json('0.5'), memory: '1Gi' }
        env: [
          { name: 'RABBITMQ_DEFAULT_USER', value: 'hospital' }
          { name: 'RABBITMQ_DEFAULT_PASS', secretRef: 'password' }
        ]
      }]
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
}

// ---- database jobs, started by the pipeline before new revisions are deployed ----------------------------

resource createDatabases 'Microsoft.App/jobs@2024-03-01' = {
  name: '${prefix}-createdb'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${ids[indexOf(workloads, 'dbadmin')].id}': {} } }
  properties: {
    environmentId: cae.id
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 600
      replicaRetryLimit: 1
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      secrets: map(concat(['pg-admin-password'], map(databases, d => '${d}-db-password')), n => {
        name: n
        keyVaultUrl: '${vault.properties.vaultUri}secrets/${n}'
        identity: dbadminId
      })
    }
    template: {
      containers: [{
        name: 'createdb'
        image: 'docker.io/library/postgres:16-alpine'
        command: ['/bin/sh', '-c', replace(loadTextContent('azure/create-databases.sh'), '\r', '')]
        resources: { cpu: json('0.25'), memory: '0.5Gi' }
        env: concat(map(databases, d => { name: 'PW_${replace(d, '-', '_')}', secretRef: '${d}-db-password' }), [
          { name: 'PGHOST', value: postgres.properties.fullyQualifiedDomainName }
          { name: 'PGUSER', value: 'pgadmin' }
          { name: 'PGDATABASE', value: 'postgres' }
          { name: 'PGSSLMODE', value: 'require' }
          { name: 'PGPASSWORD', secretRef: 'pg-admin-password' }
          { name: 'DATABASES', value: replace(join(databases, ' '), '-', '_') }
        ])
      }]
    }
  }
}

resource migrate 'Microsoft.App/jobs@2024-03-01' = [for d in databases: {
  name: '${prefix}-mig-${d}'
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${ids[indexOf(workloads, d)].id}': {} } }
  properties: {
    environmentId: cae.id
    configuration: {
      triggerType: 'Manual'
      replicaTimeout: 600
      replicaRetryLimit: 1
      manualTriggerConfig: { parallelism: 1, replicaCompletionCount: 1 }
      registries: [{ server: acr.properties.loginServer, identity: ids[indexOf(workloads, d)].id }]
      secrets: [for n in concat(['${d}-database-url', 'patient-ref-hmac-key'], extraSecrets[?d] ?? []): {
        name: n
        keyVaultUrl: '${vault.properties.vaultUri}secrets/${n}'
        identity: ids[indexOf(workloads, d)].id
      }]
    }
    template: {
      containers: [{
        name: 'migrate'
        image: '${acr.properties.loginServer}/${d}:${imageTag}'
        command: d == 'agents'
          ? ['/bin/sh', '-c', 'cd agents/orchestrator && python -m common.migrate upgrade']
          : ['python', '-m', 'common.start', '--migrate-only']
        resources: { cpu: json('0.5'), memory: '1Gi' }
        env: concat(extraEnv[?d] ?? [], [
          { name: 'SERVICE_NAME', value: '${d}-migration' }
          { name: 'RUN_MIGRATIONS', value: 'true' }
          { name: 'DATABASE_URL', secretRef: '${d}-database-url' }
          { name: 'PATIENT_REF_HMAC_KEY', secretRef: 'patient-ref-hmac-key' }
        ])
      }]
    }
  }
}]

// ---- what the GitHub pipeline may change: only these apps and jobs -----------------------------------------------

resource deployId 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = { name: 'id-deploy-${suffix}' }
var contributor = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'b24988ac-6180-42a0-ab88-20f7382dd24c')
var identityOperator = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'f1a07417-d97a-45cb-824c-7a7467783830')
var deployable = concat(services, agents, ['gateway', 'web', 'mcp', 'agents'])

resource appRef 'Microsoft.App/containerApps@2024-03-01' existing = [for a in deployable: { name: '${prefix}-${a}' }]
resource appRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for (a, i) in deployable: {
  name: guid(resourceGroup().id, suffix, 'deploy', a)
  scope: appRef[i]
  properties: { roleDefinitionId: contributor, principalId: deployId.properties.principalId, principalType: 'ServicePrincipal' }
  dependsOn: [serviceApps, agentApps, gateway, web, mcp, orchestrator]
}]
resource jobRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for (d, i) in databases: {
  name: guid(resourceGroup().id, suffix, 'deploy-job', d)
  scope: migrate[i]
  properties: { roleDefinitionId: contributor, principalId: deployId.properties.principalId, principalType: 'ServicePrincipal' }
}]
resource environmentRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(cae.id, 'deploy')
  scope: cae
  properties: { roleDefinitionId: contributor, principalId: deployId.properties.principalId, principalType: 'ServicePrincipal' }
}
resource identityRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for (w, i) in workloads: {
  name: guid(resourceGroup().id, suffix, 'deploy-identity', w)
  scope: ids[i]
  properties: { roleDefinitionId: identityOperator, principalId: deployId.properties.principalId, principalType: 'ServicePrincipal' }
}]

output webUrl string = 'https://${web.outputs.fqdn}'
output gatewayUrl string = 'https://${gateway.outputs.fqdn}'
