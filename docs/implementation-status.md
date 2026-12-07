# Implementation status

- [x] Phase 0. Installable package, configuration, deterministic fixtures and offline commands.
- [x] Phase 1. Electricity Maps and CSV adapters, validated ETL, local and Blob storage, idempotency tests. Electricity Maps contract and Blob writes were tested with mocks.
- [x] Phase 2. CPU XGBoost, baselines, chronological backtests and reproducible artifacts.
- [x] Phase 3. Constrained scheduling, four scenarios, paired actuals scoring and exports.
- [x] Phase 4. Five-page Streamlit demo and offline smoke tests.
- [x] Phase 5 preflight. Azure MCP and CLI verified the empty `rg-carbonshift-dev` group in North Central US. Bicep built and both group-scoped what-if previews succeeded. Cost and preview evidence are saved.
- [x] Phase 5 deployment. Azure registered the approved providers and deployed the Function and private Blob Storage into `rg-carbonshift-dev`. The manual ingestion succeeded for three synthetic zones, and Azure Monitor recorded the hourly execution with successful Blob writes. See [cloud verification](azure-verification.md) for run evidence and the direct Blob-read permission limit.
- [x] Phase 6. CI, documentation, screenshots and a clean-install check. Thirteen tests and Ruff passed on Python 3.12 and 3.13. The synthetic dataset, forecast, metrics, and schedule CSVs checked across both runs were byte-identical.
- [x] Public dashboard. Deployed the Streamlit demo on Free Linux App Service in Sweden Central inside `rg-carbonshift-dev`. A fresh browser verified the WebSocket and all five pages. [Hosting record](dashboard-hosting.md)

The protected live Electricity Maps flow requires a key with configured-zone access. Public zone discovery, offline fallback and mocked requests were verified. Docker Compose configuration passed validation. A container build requires a running Docker engine.
