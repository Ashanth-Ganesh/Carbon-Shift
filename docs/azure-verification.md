# Azure deployment verification

The project owner approved the full Functions + Blob deployment and provider registration on December 6, 2026. Azure CLI and Azure MCP verified the default Azure for Students subscription and the tagged `rg-carbonshift-dev` group in North Central US. After provider registration, a fresh what-if showed the eight approved creates inside that group. The incremental Bicep deployment and the Function's Linux remote build succeeded.

| Component | Deployed resource |
|---|---|
| Function App | `func-carbonshift-dev-fdu3lowyn4egs` |
| Flex Consumption plan | `plan-carbonshift-dev` |
| Storage account | `stcshiftdevfdu3lowyn4egs` |
| Private Blob containers | `raw`, `curated`, `deployments` |
| Storage access | Function managed identity with Blob Data Owner scoped to the dedicated account |

Azure listed the `IngestManual` HTTP trigger and `IngestHourly` timer trigger. An authenticated `POST /api/ingest` returned HTTP 200 at 19:01:56 UTC on December 6 with run ID `20261206T190156-7fd408c7bc`. The Function reported a published synthetic manifest, no warnings, and curated Parquet paths for California ISO, PJM, and ERCOT. The response is emitted after the pipeline writes raw JSON, curated Parquet, and the run manifest using the Function's managed identity.

Azure Monitor recorded 12 successful `PutBlob` calls in the 19:01 UTC minute. A separate unauthenticated request returned HTTP 401. Azure verified that Blob Storage requires HTTPS and disables both anonymous blob access and account shared-key access.

The deployed settings confirmed Blob storage, the synthetic provider, and a timer expression of `0 8 * * * *`. The first scheduled check was due at 19:08 UTC. In the 19:09 UTC bucket, Azure Monitor recorded one on-demand Function execution and eight successful Blob writes. No authenticated manual request was sent during that window. The metrics were retrieved at 19:10:31 UTC. [Functions platform metrics](https://learn.microsoft.com/en-us/azure/azure-functions/monitor-functions-reference)

The deployer's Entra identity lacks direct Blob data-read access. Azure MCP and CLI confirmed the restriction. The containers remain private and the existing Function identity writes the data.
