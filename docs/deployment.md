# Azure deployment and cleanup

The verified group is `rg-carbonshift-dev` in **North Central US** (`northcentralus`), in the enabled default **Azure for Students** subscription. The group is tagged `project=CarbonShift` and `environment=dev`. North Central US is the US location allowed by the subscription policy that also lists both services. See the [validation and what-if evidence](azure-what-if.md).

The Functions + Blob option was deployed on December 6, 2026. The Function App is `func-carbonshift-dev-fdu3lowyn4egs` and its dedicated storage account is `stcshiftdevfdu3lowyn4egs`. The app uses the synthetic fixture. See the [cloud verification record](azure-verification.md).

### Options and estimated monthly costs

| Component | Assumption | Estimated USD/month |
|---|---|---:|
| Blob capacity | 1 GB Hot Standard LRS at $0.0208/GB-month | $0.0208 |
| Blob operations | 10,000 writes at $0.05 and 10,000 reads at $0.004 | $0.0540 |
| Function requests | 750 executions at $0.000004 per 10 | $0.0003 |
| Function memory time | 750 runs × 30 sec × 2 GB × $0.000026/GB-s | $1.1700 |

Functions + Blob costs about **$1.25/month at retail** under these assumptions, or about **$0.08/month** if the subscription qualifies for and has capacity in the shared Functions free grant. Blob-only is about **$0.08/month** at the same storage load. These figures estimate the first month at the stated storage size and transaction volume. Storage can grow as raw snapshots accumulate. External provider fees, transfer outside this scenario, and taxes are excluded. The plan uses scale-to-zero without always-ready instances. [Azure Retail Prices API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices) · [Azure Functions pricing](https://azure.microsoft.com/en-us/pricing/details/functions/) · [Blob Storage pricing](https://azure.microsoft.com/en-us/pricing/details/storage/blobs/)

### Verify scope and build

Run from the repository root.

```powershell
$account = az account show --query '{name:name,id:id,state:state,isDefault:isDefault}' -o json | ConvertFrom-Json
if ($account.name -ne 'Azure for Students' -or $account.state -ne 'Enabled' -or -not $account.isDefault) {
    throw 'Select the intended Azure for Students subscription before proceeding.'
}
$subscription = $account.id
$group = 'rg-carbonshift-dev'
$scope = az group show --name $group --subscription $subscription -o json | ConvertFrom-Json
if ($scope.tags.project -ne 'CarbonShift' -or $scope.tags.environment -ne 'dev' -or $scope.location -ne 'northcentralus') {
    throw 'CarbonShift resource-group verification failed.'
}
$location = $scope.location
az resource list --resource-group $group --subscription $subscription --query '[].{name:name,type:type}' -o table
az bicep build --file infra/main.bicep --outfile infra/main.compiled.json
python scripts/package_function.py
```

Install the local Bicep CLI if needed. The generated Function source ZIP contains shared ETL modules, configuration, pinned requirements and the synthetic fixture. [Azure Functions package deployment](https://learn.microsoft.com/en-us/azure/azure-functions/deployment-zip-push)

### Deployment after explicit approval

`Microsoft.Web` and `Microsoft.App` were registered with explicit authorization on December 6, 2026. For a new subscription, check registration first and obtain approval before registering providers. Blob-only needs `Microsoft.Storage`. [Azure provider registration](https://learn.microsoft.com/en-us/azure/azure-resource-manager/resource-manager-register-provider-errors) · [Flex Consumption requirements](https://learn.microsoft.com/en-us/azure/azure-functions/flex-consumption-plan)

```powershell
# Run only with explicit subscription-wide registration approval.
az provider register --namespace Microsoft.Web --subscription $subscription --wait
az provider register --namespace Microsoft.App --subscription $subscription --wait
```

Set `$enableFunction = 'false'` to use the Blob-only template. The default deploys in synthetic demo mode. For live ingestion, set `dataProvider=electricity_maps` and supply the secure `electricityMapsApiKey` through a private deployment parameter file or another approved secret source.

```powershell
$enableFunction = 'true'
$templateArgs = @('--resource-group', $group, '--subscription', $subscription,
    '--template-file', 'infra/main.compiled.json', '--mode', 'Incremental',
    '--parameters', "location=$location", "deployFunction=$enableFunction")
az deployment group validate @templateArgs
az deployment group what-if @templateArgs --result-format ResourceIdOnly

# Execute only after explicit approval and review of scoped changes.
az deployment group create @templateArgs --name carbonshift-dev
```

Read the names from the deployment outputs. For the full option, publish the source package with a Linux remote build after the managed-identity role is ready.

```powershell
$result = az deployment group show --name carbonshift-dev --resource-group $group --subscription $subscription --query properties.outputs -o json | ConvertFrom-Json
$appName = $result.functionAppName.value
$storageName = $result.storageAccountName.value
if ($appName) {
    az functionapp deployment source config-zip --resource-group $group --name $appName --subscription $subscription --src dist/carbonshift-function.zip --build-remote true
    az functionapp function list --resource-group $group --name $appName --subscription $subscription --query '[].name' -o tsv
}
```

The hourly timer runs at minute 08 UTC. Verify the manual endpoint response and observe the next timer run via the Blob manifest or the app's available Function logs. The verifying identity needs scoped Blob Data Reader rights. Obtain approval before granting any additional identity or role.

```powershell
$key = az functionapp keys list --resource-group $group --name $appName --subscription $subscription --query 'functionKeys.default' -o tsv
if (-not $key) { throw 'The Function host key is not available yet.' }
$hostName = az resource show --resource-group $group --name $appName --subscription $subscription --resource-type Microsoft.Web/sites --api-version 2025-03-01 --query properties.defaultHostName -o tsv
if (-not $hostName) { throw 'The deployed Function hostname was not returned.' }
try {
    Invoke-RestMethod -Method Post -Uri "https://$hostName/api/ingest" -Headers @{'x-functions-key' = $key}
} finally {
    Remove-Variable key
}
az storage blob list --account-name $storageName --container-name curated --auth-mode login --subscription $subscription --prefix v1/ --query '[].name' -o tsv
```

Expected results include raw run snapshots, `curated/v1/latest.json` and per-zone Parquet objects. In Blob-only mode, authorize the local identity on this account, set `STORAGE_BACKEND=blob` and `AZURE_STORAGE_ACCOUNT_URL`, and run the existing ingest CLI from an hourly local task. Training runs locally. The separate public app serves synthetic reports. [Dashboard hosting](dashboard-hosting.md)

The deployer's current identity can inspect the resources and platform metrics. Direct object listing or downloads require Blob Data Reader on the dedicated account or relevant private containers.

For an hourly run, compare the minute-level Function executions and successful Blob writes around minute 08 UTC. Platform metrics can take several minutes to appear. [Functions monitoring](https://learn.microsoft.com/en-us/azure/azure-functions/monitor-functions-reference)

```powershell
$appId = az resource show --resource-group $group --name $appName --subscription $subscription --resource-type Microsoft.Web/sites --query id -o tsv
$storageId = az storage account show --resource-group $group --name $storageName --subscription $subscription --query id -o tsv
$since = [DateTime]::UtcNow.AddHours(-1).ToString('yyyy-MM-ddTHH:mm:ssZ')
az monitor metrics list --resource $appId --subscription $subscription --namespace Microsoft.Web/sites --metric OnDemandFunctionExecutionCount --interval PT1M --aggregation Total --start-time $since
az monitor metrics list --resource "$storageId/blobServices/default" --subscription $subscription --namespace Microsoft.Storage/storageAccounts/blobServices --metric Transactions --filter "ApiName eq 'PutBlob' and ResponseType eq 'Success'" --interval PT1M --aggregation Total --start-time $since
```

### Cleanup

The resource group is a management and deletion boundary. Subscription credits and quotas are shared. Before deleting anything, verify the active subscription, exact group, tags and full inventory, export any needed data, and obtain separate explicit approval. Deleting the group permanently removes its data and all resources below it.

```powershell
az group show --name $group --subscription $subscription --query '{name:name,tags:tags,location:location}'
az resource list --resource-group $group --subscription $subscription -o table
# Execute only with separate cleanup approval.
az group delete --name rg-carbonshift-dev --subscription $subscription
```
