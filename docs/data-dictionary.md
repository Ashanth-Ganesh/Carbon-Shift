# Data dictionary

All timestamps are timezone-aware UTC. An hourly carbon value applies from its timestamp to the next UTC hour.

| Data | Location | Principal fields |
|---|---|---|
| Provider payloads | `raw/v1/<provider>/<run>/<zone>/<part>.json` | Original provider payloads or equivalent synthetic JSON envelope |
| Curated observations | `curated/v1/<provider>/<zone>.parquet` | Zone, UTC observation and retrieval times, intensity in g CO₂e/kWh, provider, signal and record types, estimated flag |
| Run manifest | `curated/v1/latest.json` | Run ID, requested and effective provider, active zones, newest observation, retrieval time and warnings |
| Forecast | `reports/<source>/forecast.csv` | Zone, UTC issue and target times, predicted intensity, model version, forecast method and provider |
| Held-out predictions | `reports/<source>/forecast_predictions.csv` | Zone, issue and target times, actual, three model predictions and evaluation model lineage |
| Workloads | Generated or supplied with `--jobs` | Job ID, profile, UTC earliest/deadline, duration in minutes, region allowlist, default region, kW, optional USD budget, residency and maximum deferral |
| Policy outcomes | `recommendations.csv` and `schedules.csv` | Workload and forecast provenance, policy, baseline and selected slots, expected emissions/cost, feasibility, explanation and held-out score where available |
| Scenario summaries | `current_summary.csv` and `scenario_summary.csv` | Total jobs, common paired jobs, feasibility, emissions, reduction, cost, delay and violations |
| Trade-off candidates | `pareto_candidates.csv` | Per-job dominated points removed across estimated cost and carbon |
