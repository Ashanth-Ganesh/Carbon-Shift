# Public dashboard hosting

The public dashboard uses a Linux Python 3.12 App Service on the Free F1 plan. Azure returned zero F1 quota for this subscription in North Central US and Germany West Central. Sweden Central passed provider validation. The dashboard plan and app are scoped to `rg-carbonshift-dev`. [Azure App Service pricing](https://azure.microsoft.com/en-us/pricing/details/app-service/linux/)

[Open the public dashboard](https://carbonshift-dev-fdu3lowyn4egs.azurewebsites.net/)

On December 7, 2026, Azure completed the source ZIP deployment. The readiness endpoint returned HTTP 200. A fresh Chrome session connected without Azure credentials, negotiated the Streamlit WebSocket, and rendered all five pages.

The deployment ZIP includes the shared Streamlit UI, packaged synthetic forecasts, experiment results, and charts. The hosted dashboard reads its bundled reports. The ingestion Function's outputs stay in private Blob Storage, and CPU forecasting still runs locally. Refresh the public demo by rebuilding the seeded demo reports and redeploying the ZIP. The dashboard package excludes live report folders, local settings, and custom workloads.

## Rebuild and publish

Use the verified Azure for Students subscription and the scope checks in [Azure deployment](deployment.md). The dashboard uses its own Bicep template.

```powershell
python scripts/package_dashboard.py
az bicep build --file infra/dashboard.bicep --outfile infra/dashboard.compiled.json
$dashboardArgs = @('--resource-group', $group, '--subscription', $subscription,
    '--template-file', 'infra/dashboard.compiled.json', '--mode', 'Incremental',
    '--parameters', 'location=swedencentral')
az deployment group validate @dashboardArgs
az deployment group what-if @dashboardArgs
az deployment group create @dashboardArgs --name carbonshift-dashboard-dev
$dashboard = az deployment group show --resource-group $group --subscription $subscription --name carbonshift-dashboard-dev --query properties.outputs -o json | ConvertFrom-Json
az webapp deploy --resource-group $group --subscription $subscription --name $dashboard.appName.value --src-path dist/carbonshift-dashboard.zip --type zip
```

Azure builds the Python requirements from the source ZIP. The app uses HTTPS and Streamlit's WebSocket connection. The Free F1 tier is intended for demos and has daily compute limits. [Azure Python deployment](https://learn.microsoft.com/en-us/azure/app-service/quickstart-python) · [App Service Free tier](https://azure.microsoft.com/en-us/pricing/details/app-service/linux/)

## Enable the private workspace

The optional workspace adds the private `dashboard-data` container to the existing storage account in `rg-carbonshift-dev`. The App Service system-assigned identity receives Storage Blob Data Contributor on that container. Each account can preview its own uploads, and the account records store salted scrypt password hashes. Hosted account creation uses a shared invite code of at least 16 characters. Sign-in checks the supplied email against the account record. [Azure container-level permissions](https://learn.microsoft.com/en-us/azure/storage/common/storage-auth-aad-rbac-cli)

After approval, set `enablePrivateWorkspace=true` and supply a confidential `workspaceInviteCode` using an ignored parameter file such as `infra/dashboard.private.json`. Keep the workspace enabled when redeploying an enabled app. Deploy the infrastructure before uploading the dashboard ZIP. On Azure App Service, the workspace defaults to disabled until the explicit Blob settings are applied.

Azure validation and what-if confirm the planned dashboard update, the private container, and the role assignment scoped to that container. The updated package and local upload flow passed verification. Live Blob upload verification follows the approved deployment.

For an example month with 1 GB stored, 1,000 writes, 10,000 reads, and 1 GB of intercontinental transfer between Sweden Central and North Central US, the estimated added cost is about **$0.08** before any additional list requests. Actual costs follow usage. [Blob Storage pricing](https://azure.microsoft.com/en-us/pricing/details/storage/blobs/) · [Bandwidth pricing](https://azure.microsoft.com/en-us/pricing/details/bandwidth/)
