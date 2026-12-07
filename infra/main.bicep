targetScope = 'resourceGroup'

@description('A location approved by the subscription and available for the chosen services.')
param location string = resourceGroup().location

@allowed([
  'dev'
])
param environmentName string = 'dev'

@description('Set false for an optional Storage-only deployment using a local ingestion runner.')
param deployFunction bool = true

@allowed([
  'demo'
  'electricity_maps'
])
param dataProvider string = 'demo'

@secure()
@description('Only needed for Electricity Maps ingestion. Supply through a private parameter source.')
param electricityMapsApiKey string = ''

var suffix = uniqueString(resourceGroup().id, 'CarbonShift')
var storageName = 'stcshift${environmentName}${suffix}'
var functionName = 'func-carbonshift-${environmentName}-${suffix}'
var tags = {
  project: 'CarbonShift'
  environment: environmentName
}

resource storage 'Microsoft.Storage/storageAccounts@2025-06-01' = {
  name: storageName
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: {
    name: 'Standard_LRS'
  }
  properties: {
    accessTier: 'Hot'
    allowBlobPublicAccess: false
    allowSharedKeyAccess: false
    defaultToOAuthAuthentication: true
    minimumTlsVersion: 'TLS1_2'
    supportsHttpsTrafficOnly: true
  }
}

resource blob 'Microsoft.Storage/storageAccounts/blobServices@2025-06-01' = {
  parent: storage
  name: 'default'
}

resource raw 'Microsoft.Storage/storageAccounts/blobServices/containers@2025-06-01' = {
  parent: blob
  name: 'raw'
  properties: {
    publicAccess: 'None'
  }
}

resource curated 'Microsoft.Storage/storageAccounts/blobServices/containers@2025-06-01' = {
  parent: blob
  name: 'curated'
  properties: {
    publicAccess: 'None'
  }
}

resource packages 'Microsoft.Storage/storageAccounts/blobServices/containers@2025-06-01' = if (deployFunction) {
  parent: blob
  name: 'deployments'
  properties: {
    publicAccess: 'None'
  }
}

resource plan 'Microsoft.Web/serverfarms@2025-03-01' = if (deployFunction) {
  name: 'plan-carbonshift-${environmentName}'
  location: location
  kind: 'functionapp'
  tags: tags
  sku: {
    tier: 'FlexConsumption'
    name: 'FC1'
  }
  properties: {
    reserved: true
  }
}

resource functionApp 'Microsoft.Web/sites@2025-03-01' = if (deployFunction) {
  name: functionName
  location: location
  kind: 'functionapp,linux'
  tags: tags
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    httpsOnly: true
    serverFarmId: plan!.id
    functionAppConfig: {
      deployment: {
        storage: {
          type: 'blobContainer'
          value: '${storage.properties.primaryEndpoints.blob}${packages!.name}'
          authentication: {
            type: 'SystemAssignedIdentity'
          }
        }
      }
      runtime: {
        name: 'python'
        version: '3.12'
      }
      scaleAndConcurrency: {
        instanceMemoryMB: 2048
        maximumInstanceCount: 40
        triggers: {
          http: {
            perInstanceConcurrency: 1
          }
        }
      }
    }
    siteConfig: {
      minTlsVersion: '1.2'
      scmMinTlsVersion: '1.2'
      ftpsState: 'Disabled'
      appSettings: concat([
        { name: 'AzureWebJobsStorage__accountName', value: storage.name }
        { name: 'AZURE_STORAGE_ACCOUNT_URL', value: storage.properties.primaryEndpoints.blob }
        { name: 'STORAGE_BACKEND', value: 'blob' }
        { name: 'APP_ENV', value: environmentName }
        { name: 'DATA_PROVIDER', value: dataProvider }
        { name: 'CARBON_HISTORY_DAYS', value: '2' }
        { name: 'CARBONSHIFT_TIMER_SCHEDULE', value: '0 8 * * * *' }
      ], empty(electricityMapsApiKey) ? [] : [
        { name: 'ELECTRICITY_MAPS_API_KEY', value: electricityMapsApiKey }
      ])
    }
  }
}

// Timer state and the deployment package need Blob access on this dedicated account.
var blobOwner = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'b7e6dc6d-f1e8-4753-8033-0f276bb0955b')
resource functionStorageAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (deployFunction) {
  scope: storage
  name: guid(storage.id, functionName, blobOwner)
  properties: {
    roleDefinitionId: blobOwner
    principalId: functionApp!.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

output storageAccountName string = storage.name
output storageBlobUrl string = storage.properties.primaryEndpoints.blob
output functionAppName string = deployFunction ? functionApp!.name : ''
