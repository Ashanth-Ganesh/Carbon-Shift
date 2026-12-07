# Azure validation and what-if evidence

The Azure for Students subscription was verified through both Azure MCP and CLI. A subscription policy limits resource deployment locations. North Central US is on the allowed list and appears in both the Flex Consumption and Storage region results. The dedicated `rg-carbonshift-dev` group is tagged `project=CarbonShift`, `environment=dev`. CLI and MCP both returned an empty group inventory.

Bicep CLI 0.49.2 built and linted `infra/main.bicep`. The following group-scoped Azure provider validations and incremental what-if previews succeeded on December 5, 2026. IDs are omitted.

| Resource | Functions + Blob | Blob-only |
|---|---|---|
| CarbonShift Standard_LRS storage account | Create | Create |
| Default blob service | Create | Create |
| `raw` container | Create | Create |
| `curated` container | Create | Create |
| `deployments` container | Create | |
| `plan-carbonshift-dev` FC1 plan | Create | |
| CarbonShift Python Function App | Create | |
| Storage-account-scoped Blob Data Owner assignment | Create | |
| Modification or deletion | 0 | 0 |

`Microsoft.Storage` was registered. `Microsoft.Web` and `Microsoft.App` were unregistered before and after the previews. Validation can succeed before a provider is registered. Function quota and actual deployment eligibility remain unverified until registration and deployment are approved. Group inventory remained empty after validation.
