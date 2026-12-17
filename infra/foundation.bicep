// Shared cloud resources. Only adds resources; nothing that already exists in the group is changed.
targetScope = 'resourceGroup'

param location string = 'eastus2'
param suffix string = 'ashu-capstone3'
@description('A deleted vault keeps its name for seven days, so a rebuild needs a new one.')
param vaultName string = 'kv-${suffix}-r2'
param chatCapacity int = 100
param embedCapacity int = 50
@description('Standard has its own regional quota. GlobalStandard shares one quota across the subscription.')
param embedSku string = 'Standard'
@description('GitHub repository whose main branch may deploy, with the permanent ids that GitHub puts in its token.')
param githubRepository string = 'AshutoshKY125@155048384/EY-capstone-3@1500572901'
param searchSku string = 'basic'
@description('Separate because AI Search capacity differs between regions.')
param searchLocation string = 'eastus'
@description('Needs the Microsoft.ServiceBus provider, which a subscription administrator registers.')
param deployServiceBus bool = false
@description('Needs the Microsoft.ApiManagement provider, which a subscription administrator registers.')
param deployApiManagement bool = false
param apimPublisherEmail string = 'platform@example.com'
param monthlyBudget int = 100
param budgetStart string = utcNow('yyyy-MM-01')

@secure()
param pgPassword string
@secure()
@description('Secret name to value. Names use hyphens, as Key Vault requires.')
param secrets object
@secure()
@description('Database name (with hyphens) to its own password.')
param databasePasswords object

var compact = replace(suffix, '-', '')
var tags = { project: 'ashu-capstone3', data: 'synthetic' }
var services = ['identity', 'patient', 'doctor-staff', 'appointment', 'emr', 'lab', 'pharmacy', 'billing', 'bed-ward', 'notification']
var agents = ['concierge', 'triage', 'clinical-docs', 'lab-results', 'pharmacy-safety', 'billing-insurance', 'operations']
var agentsWithSearch = ['concierge', 'triage', 'lab-results', 'pharmacy-safety', 'billing-insurance']
var workloads = concat(services, ['gateway', 'web', 'mcp', 'agents', 'dbadmin', 'otel'], map(agents, a => 'agent-${a}'))
var modelUsers = concat(['agents'], map(agents, a => 'agent-${a}'))
var events = loadJsonContent('../events/catalogue.json')
var topics = union(map(items(events), e => e.value.topic), [])
var pairs = union(flatten(map(items(events), e => map(e.value.consumers, c => '${e.value.topic}|${c}'))), [])

// Which workload may read which secret. Anything not listed is refused by Key Vault.
var common = ['service-client-secret', 'patient-ref-hmac-key', 'broker-url']
var databases = concat(services, ['agents'])
var secretAccess = concat(
  flatten(map(services, s => map(concat(common, ['${s}-database-url']), k => { workload: s, secret: k }))),
  [
    { workload: 'identity', secret: 'jwt-private-key-b64' }
    { workload: 'identity', secret: 'demo-password' }
    { workload: 'patient', secret: 'field-encryption-key' }
    { workload: 'agents', secret: 'service-client-secret' }
    { workload: 'agents', secret: 'patient-ref-hmac-key' }
    { workload: 'agents', secret: 'agents-database-url' }
    { workload: 'agents', secret: 'broker-url' }
    { workload: 'dbadmin', secret: 'pg-admin-password' }
    { workload: 'dbadmin', secret: 'broker-password' }
    { workload: 'mcp', secret: 'service-client-secret' }
    { workload: 'mcp', secret: 'patient-ref-hmac-key' }
    { workload: 'gateway', secret: 'patient-ref-hmac-key' }
    { workload: 'otel', secret: 'appinsights-connection' }
  ],
  flatten(map(agents, a => map(['service-client-secret', 'patient-ref-hmac-key'], k => { workload: 'agent-${a}', secret: k }))),
  map(databases, d => { workload: 'dbadmin', secret: '${d}-db-password' }))

var roles = {
  acrPush: '8311e382-0749-4cb8-b61a-304f252e45ec'
  acrPull: '7f951dda-4ed3-4680-a7ca-43fe172d538d'
  secretsUser: '4633458b-17de-408a-b874-0445c86b69e6'
  blobContributor: 'ba92f5b4-2d11-453d-a403-e96b0029c9fe'
  openAiUser: '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
  foundryUser: '53ca6127-db72-4b80-b1b0-d745d6d5456d'
  searchIndexReader: '1407120a-92aa-4202-b7e9-c0e197c71c8f'
  serviceBusSender: '69a216fc-b8fb-44d8-bc22-1f3c2cd27a39'
  serviceBusReceiver: '4f6d3b9b-027b-4f4c-9142-0e5a2a2247e0'
}

resource ids 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = [for w in workloads: {
  name: 'id-${w}-${suffix}'
  location: location
  tags: tags
}]

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: 'acr${compact}'
  location: location
  tags: tags
  sku: { name: 'Basic' }
  properties: { adminUserEnabled: false }
}

resource acrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for (w, i) in workloads: {
  name: guid(acr.id, w, roles.acrPull)
  scope: acr
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.acrPull)
    principalId: ids[i].properties.principalId
    principalType: 'ServicePrincipal'
  }
}]

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: vaultName
  location: location
  tags: tags
  properties: {
    tenantId: tenant().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
  }
}

resource vaultSecrets 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = [for name in objectKeys(secrets): {
  parent: vault
  name: name
  properties: { value: secrets[name] }
}]

resource dbSecrets 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = [for s in databases: {
  parent: vault
  name: '${s}-database-url'
  properties: {
    value: 'postgresql+psycopg://${replace(s, '-', '_')}:${databasePasswords[s]}@${postgres.properties.fullyQualifiedDomainName}/${replace(s, '-', '_')}?sslmode=require'
  }
}]

resource dbPasswordSecrets 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = [for s in databases: {
  parent: vault
  name: '${s}-db-password'
  properties: { value: databasePasswords[s] }
}]

resource brokerSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: vault
  name: 'broker-url'
  properties: { value: 'amqp://hospital:${secrets['broker-password']}@${suffix}-broker:5672/' }
}

resource adminSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: vault
  name: 'pg-admin-password'
  properties: { value: pgPassword }
}

resource secretRoles 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for a in secretAccess: {
  name: guid(vault.id, a.workload, a.secret)
  scope: secretRef[indexOf(secretNames, a.secret)]
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.secretsUser)
    principalId: ids[indexOf(workloads, a.workload)].properties.principalId
    principalType: 'ServicePrincipal'
  }
  dependsOn: [vaultSecrets, dbSecrets, dbPasswordSecrets, brokerSecret, adminSecret, insightsSecret]
}]
var secretNames = union(map(secretAccess, a => a.secret), [])
resource secretRef 'Microsoft.KeyVault/vaults/secrets@2023-07-01' existing = [for n in secretNames: {
  parent: vault
  name: n
}]

resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: 'pg-${suffix}'
  location: location
  tags: tags
  sku: { name: 'Standard_B2s', tier: 'Burstable' }
  properties: {
    version: '16'
    administratorLogin: 'pgadmin'
    administratorLoginPassword: pgPassword
    storage: { storageSizeGB: 32 }
    backup: { backupRetentionDays: 7, geoRedundantBackup: 'Disabled' }
    highAvailability: { mode: 'Disabled' }
  }
}

// Container Apps reach the server over Azure's network. A private endpoint is the next hardening step.
resource pgFirewall 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2024-08-01' = {
  parent: postgres
  name: 'AllowAzureServices'
  properties: { startIpAddress: '0.0.0.0', endIpAddress: '0.0.0.0' }
}

resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: 'st${compact}'
  location: location
  tags: tags
  sku: { name: 'Standard_LRS' }
  kind: 'StorageV2'
  properties: {
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
  }
  resource blobs 'blobServices' = {
    name: 'default'
    resource invoices 'containers' = { name: 'invoices' }
  }
}

resource blobRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(storage.id, 'billing', roles.blobContributor)
  scope: storage::blobs::invoices
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.blobContributor)
    principalId: ids[indexOf(workloads, 'billing')].properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource search 'Microsoft.Search/searchServices@2024-06-01-preview' = {
  name: 'srch-${suffix}'
  location: searchLocation
  tags: tags
  sku: { name: searchSku }
  properties: {
    replicaCount: 1
    partitionCount: 1
    authOptions: { aadOrApiKey: { aadAuthFailureMode: 'http401WithBearerChallenge' } }
  }
}

resource searchRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for a in agentsWithSearch: {
  name: guid(search.id, 'agent-${a}', roles.searchIndexReader)
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.searchIndexReader)
    principalId: ids[indexOf(workloads, 'agent-${a}')].properties.principalId
    principalType: 'ServicePrincipal'
  }
}]

resource foundry 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: 'foundry-${suffix}'
  location: location
  tags: tags
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: {
    customSubDomainName: 'foundry-${suffix}'
    allowProjectManagement: true
    publicNetworkAccess: 'Enabled'
  }
  resource project 'projects' = {
    name: 'proj-${suffix}'
    location: location
    tags: tags
    identity: { type: 'SystemAssigned' }
    properties: { displayName: 'Smart Hospital' }
  }
}

resource chatModel 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: foundry
  name: 'gpt-4.1'
  sku: { name: 'GlobalStandard', capacity: chatCapacity }
  properties: { model: { format: 'OpenAI', name: 'gpt-4.1', version: '2025-04-14' } }
  dependsOn: [foundry::project]
}

resource embedModel 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: foundry
  name: 'text-embedding-3-small'
  sku: { name: embedSku, capacity: embedCapacity }
  properties: { model: { format: 'OpenAI', name: 'text-embedding-3-small', version: '1' } }
  dependsOn: [chatModel]
}

resource foundryRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for w in modelUsers: {
  name: guid(foundry.id, suffix, w, roles.openAiUser)
  scope: foundry
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.openAiUser)
    principalId: ids[indexOf(workloads, w)].properties.principalId
    principalType: 'ServicePrincipal'
  }
}]

// Lets the billing agent use the one agent that is hosted in Foundry Agent Service.
resource foundryAgentRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(foundry.id, suffix, 'agent-billing-insurance', roles.foundryUser)
  scope: foundry
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.foundryUser)
    principalId: ids[indexOf(workloads, 'agent-billing-insurance')].properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// The daily cap limits the cost of a runaway log.
resource workspace 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-${suffix}'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    workspaceCapping: { dailyQuotaGb: 5 }
  }
}

resource insights 'Microsoft.Insights/components@2020-02-02' = {
  name: 'appi-${suffix}'
  location: location
  tags: tags
  kind: 'web'
  properties: { Application_Type: 'web', WorkspaceResourceId: workspace.id, IngestionMode: 'LogAnalytics' }
}

resource insightsSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: vault
  name: 'appinsights-connection'
  properties: { value: insights.properties.ConnectionString }
}

resource appsEnvironment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-${suffix}'
  location: location
  tags: tags
  properties: {
    workloadProfiles: [{ name: 'Consumption', workloadProfileType: 'Consumption' }]
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: { customerId: workspace.properties.customerId, sharedKey: workspace.listKeys().primarySharedKey }
    }
    // Encrypts traffic between the apps.
    peerTrafficConfiguration: { encryption: { enabled: true } }
  }
}

// The pipeline signs in with a GitHub token, so no Azure secret is stored in GitHub.
resource deployId 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-deploy-${suffix}'
  location: location
  tags: tags
  resource github 'federatedIdentityCredentials' = {
    name: 'github-main'
    properties: {
      issuer: 'https://token.actions.githubusercontent.com'
      subject: 'repo:${githubRepository}:ref:refs/heads/main'
      audiences: ['api://AzureADTokenExchange']
    }
  }
}

resource deployPush 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, 'deploy', roles.acrPush)
  scope: acr
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.acrPush)
    principalId: deployId.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource bus 'Microsoft.ServiceBus/namespaces@2022-10-01-preview' = if (deployServiceBus) {
  name: 'sb-${suffix}'
  location: location
  tags: tags
  sku: { name: 'Standard', tier: 'Standard' }
  properties: { disableLocalAuth: true, minimumTlsVersion: '1.2' }
}

resource busTopics 'Microsoft.ServiceBus/namespaces/topics@2022-10-01-preview' = [for t in topics: if (deployServiceBus) {
  parent: bus
  name: t
}]

resource busSubscriptions 'Microsoft.ServiceBus/namespaces/topics/subscriptions@2022-10-01-preview' = [for p in pairs: if (deployServiceBus) {
  name: '${bus.name}/${split(p, '|')[0]}/${split(p, '|')[1]}'
  properties: { maxDeliveryCount: 5, deadLetteringOnMessageExpiration: true, lockDuration: 'PT1M' }
  dependsOn: [busTopics]
}]

resource busRoles 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for i in range(0, length(services) * 2): if (deployServiceBus) {
  name: guid(resourceGroup().id, 'sb', services[i / 2], string(i % 2))
  scope: bus
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', i % 2 == 0 ? roles.serviceBusSender : roles.serviceBusReceiver)
    principalId: ids[i / 2].properties.principalId
    principalType: 'ServicePrincipal'
  }
}]

resource apim 'Microsoft.ApiManagement/service@2023-05-01-preview' = if (deployApiManagement) {
  name: 'apim-${suffix}'
  location: location
  tags: tags
  sku: { name: 'Consumption', capacity: 0 }
  properties: { publisherName: 'CityCare Platform', publisherEmail: apimPublisherEmail }
}

// The group has no receiver yet. Add an email address to receive budget messages.
resource actionGroup 'Microsoft.Insights/actionGroups@2023-01-01' = {
  name: 'ag-${suffix}'
  location: 'global'
  tags: tags
  properties: { enabled: true, groupShortName: 'ashucap3' }
}

// Counts only resources with this project's tag, because the resource group is shared.
resource budget 'Microsoft.Consumption/budgets@2023-11-01' = {
  name: 'budget-${suffix}'
  properties: {
    category: 'Cost'
    amount: monthlyBudget
    timeGrain: 'Monthly'
    timePeriod: { startDate: budgetStart }
    filter: { tags: { name: 'project', operator: 'In', values: [tags.project] } }
    notifications: {
      at80: { enabled: true, operator: 'GreaterThan', threshold: 80, contactEmails: [], contactGroups: [actionGroup.id] }
      at100: { enabled: true, operator: 'GreaterThan', threshold: 100, contactEmails: [], contactGroups: [actionGroup.id] }
    }
  }
}

output registry string = acr.properties.loginServer
output environmentId string = appsEnvironment.id
output environmentDomain string = appsEnvironment.properties.defaultDomain
output vaultUri string = vault.properties.vaultUri
output postgresHost string = postgres.properties.fullyQualifiedDomainName
output searchEndpoint string = 'https://${search.name}.search.windows.net'
output blobEndpoint string = storage.properties.primaryEndpoints.blob
output foundryEndpoint string = 'https://foundry-${suffix}.openai.azure.com/'
output deployClientId string = deployId.properties.clientId
