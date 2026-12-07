# Architecture

```mermaid
flowchart LR
    E[Electricity Maps v5] --> P[Provider adapter]
    D[Bundled synthetic CSV] --> P
    T[Manual CLI or Azure Functions timer and HTTP] --> I[Shared Python ETL]
    P --> I
    I --> R[Versioned raw JSON]
    I --> O[Validated Parquet and run manifest]
    R -. Local files or Azure Blob .- O
    O --> M[CPU XGBoost and baseline forecasts]
    O --> V[Held-out actuals]
    M --> S[Deterministic scheduler]
    J[Seeded workloads or job CSV] --> S
    V --> A[Retrospective scoring]
    S --> A
    M --> U[Local Streamlit]
    S --> U
    A --> U
```

ETL archives the provider payload and publishes one UTC-hourly Parquet file per provider and grid zone. It replaces deduplicated partitions using an atomic local write or an Azure Blob ETag check. The latest run manifest selects one provider and the zones with usable coverage. Repeated runs retain their raw evidence while updating the curated records in place.

The forecast pipeline runs locally. It keeps models by zone, saves native XGBoost JSON, and separates the held-out and next-day predictions. The scheduler consumes forecast buckets and job constraints. Actuals enter the experiment only after schedule selection.

Azure Functions uses the same adapter and ETL modules. The cloud plan comprises one tagged storage account, private data and deployment containers, one Flex Consumption plan and a managed-identity Function App. Local filesystem runs and dashboard browsing require no Azure credentials. The Storage-only option uses the same ETL from a local scheduler.
