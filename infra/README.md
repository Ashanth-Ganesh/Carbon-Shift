# Infrastructure

`main.bicep` targets a resource group. It creates Standard_LRS StorageV2 and private containers. The default also creates a Linux Python 3.12 Flex Consumption Function and grants its system-assigned identity Blob Data Owner on the dedicated account. Use `deployFunction=false` for the Storage-only option.

See [Azure deployment and cleanup](../docs/deployment.md) for preview evidence, costs and scoped execution steps. `parameters.example.json` contains public defaults. Store real API credentials through a secure parameter source outside version control.

`dashboard.bicep` provisions the separate Free App Service used by the public Streamlit dashboard. [Dashboard packaging and hosting](../docs/dashboard-hosting.md)
