// One Container App with a managed identity, Key Vault secrets, probes, limits and an HTTP scale rule.
param name string
param location string
param tags object
param environmentId string
param registry string
param image string
param identityId string
param clientId string
param vaultUri string
param env array
param secretNames array = []
param external bool = false
param port int = 8000
param livenessPath string = '/health'
param readinessPath string = '/ready'
param minReplicas int = 1
param maxReplicas int = 3
param concurrency int = 40

resource app 'Microsoft.App/containerApps@2024-03-01' = {
  name: name
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identityId}': {} } }
  properties: {
    environmentId: environmentId
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      maxInactiveRevisions: 5
      ingress: { external: external, targetPort: port, transport: 'auto', allowInsecure: !external }
      registries: [{ server: registry, identity: identityId }]
      secrets: [for s in secretNames: { name: s, keyVaultUrl: '${vaultUri}secrets/${s}', identity: identityId }]
    }
    template: {
      terminationGracePeriodSeconds: 30
      containers: [{
        name: 'app'
        image: image
        resources: { cpu: json('0.25'), memory: '0.5Gi' }
        env: concat(env, [{ name: 'AZURE_CLIENT_ID', value: clientId }])
        probes: [
          { type: 'Startup', httpGet: { path: livenessPath, port: port }, periodSeconds: 5, failureThreshold: 30, timeoutSeconds: 3 }
          { type: 'Liveness', httpGet: { path: livenessPath, port: port }, periodSeconds: 20, failureThreshold: 3, timeoutSeconds: 3 }
          { type: 'Readiness', httpGet: { path: readinessPath, port: port }, periodSeconds: 15, failureThreshold: 4, timeoutSeconds: 8 }
        ]
      }]
      scale: {
        minReplicas: minReplicas
        maxReplicas: maxReplicas
        rules: [{ name: 'http', http: { metadata: { concurrentRequests: string(concurrency) } } }]
      }
    }
  }
}

output fqdn string = app.properties.configuration.ingress.fqdn
