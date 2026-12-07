targetScope = 'resourceGroup'

@description('A subscription-approved location with Linux Free App Service availability.')
param location string = resourceGroup().location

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

output appName string = dashboard.name
output hostname string = dashboard.properties.defaultHostName
