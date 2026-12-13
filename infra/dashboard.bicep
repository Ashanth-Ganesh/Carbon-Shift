targetScope = 'resourceGroup'

@description('A subscription-approved location with Linux Free App Service availability.')
param location string = resourceGroup().location

@description('Opt in to private workspace storage after approving the Blob usage and container-level access.')
param enablePrivateWorkspace bool = false

@secure()
@description('Shared invite for account creation. An empty value disables hosted self-registration.')
param workspaceInviteCode string = ''

var suffix = uniqueString(resourceGroup().id, 'CarbonShift')
var tags = {
  project: 'CarbonShift'
  environment: 'dev'
}

resource plan 'Microsoft.Web/serverfarms@2025-03-01' = {
  name: 'plan-carbonshift-dashboard-dev'
  location: location
  kind: 'linux'
  tags: tags
  sku: {
    name: 'F1'
    tier: 'Free'
    capacity: 1
  }
  properties: {
    reserved: true
  }
}

resource dashboard 'Microsoft.Web/sites@2025-03-01' = {
  name: 'carbonshift-dev-${suffix}'
  location: location
  kind: 'app,linux'
  tags: tags
  identity: enablePrivateWorkspace ? { type: 'SystemAssigned' } : null
  properties: {
    httpsOnly: true
    publicNetworkAccess: 'Enabled'
    serverFarmId: plan.id
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.12'
      appCommandLine: 'python -m streamlit run dashboard/app.py --server.address=0.0.0.0 --server.port=8000 --server.headless=true'
      alwaysOn: false
      webSocketsEnabled: true
      minTlsVersion: '1.2'
      scmMinTlsVersion: '1.2'
      ftpsState: 'Disabled'
      appSettings: [
        { name: 'DATA_PROVIDER', value: 'demo' }
        { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'true' }
        { name: 'WEBSITE_WARMUP_PATH', value: '/_stcore/health' }
        { name: 'WEBSITE_WARMUP_STATUSES', value: '200' }
        { name: 'CARBONSHIFT_WORKSPACE_BACKEND', value: enablePrivateWorkspace ? 'blob' : 'disabled' }
        { name: 'CARBONSHIFT_WORKSPACE_STORAGE_URL', value: enablePrivateWorkspace ? storage.properties.primaryEndpoints.blob : '' }
        { name: 'CARBONSHIFT_WORKSPACE_INVITE_CODE', value: enablePrivateWorkspace ? workspaceInviteCode : '' }
      ]
    }
  }
}

resource disableFtpBasic 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2025-03-01' = {
  parent: dashboard
  name: 'ftp'
  properties: {
    allow: false
  }
}

resource disableScmBasic 'Microsoft.Web/sites/basicPublishingCredentialsPolicies@2025-03-01' = {
  parent: dashboard
  name: 'scm'
  properties: {
    allow: false
  }
}

resource storage 'Microsoft.Storage/storageAccounts@2025-06-01' existing = {
  name: 'stcshiftdev${suffix}'
}

resource blob 'Microsoft.Storage/storageAccounts/blobServices@2025-06-01' existing = {
  parent: storage
  name: 'default'
}

resource privateWorkspace 'Microsoft.Storage/storageAccounts/blobServices/containers@2025-06-01' = if (enablePrivateWorkspace) {
  parent: blob
  name: 'dashboard-data'
  properties: {
    publicAccess: 'None'
  }
}

var blobContributor = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'ba92f5b4-2d11-453d-a403-e96b0029c9fe')
resource workspaceAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (enablePrivateWorkspace) {
  scope: privateWorkspace
  name: guid(privateWorkspace!.id, dashboard.id, blobContributor)
  properties: {
    principalId: dashboard.identity!.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: blobContributor
  }
}

output appName string = dashboard.name
output hostname string = dashboard.properties.defaultHostName
