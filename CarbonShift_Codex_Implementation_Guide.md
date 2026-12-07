# CarbonShift — Codex Implementation Guide

**Project:** Carbon-Aware Cloud Workload Optimization Platform  
**Purpose:** University cloud-computing group project and portfolio-quality demonstration  
**Primary stack:** Python 3.12+, Azure Functions, Azure Blob Storage, Azure Table Storage or Azure SQL (optional), FastAPI, Streamlit, Pandas, scikit-learn, XGBoost (primary forecasting model), Docker, pytest, GitHub Actions, Bicep.  
**Implementation philosophy:** Build a usable end-to-end system locally first, then deploy a small, low-cost Azure version. Favor explainable algorithms, repeatable experiments, and reliable demo behavior over cloud/service count.

### Binding implementation decision: no Foundry or hosted AI models

The project owner reported that their Azure for Students subscription could provision a Foundry resource/project but could not deploy GPT models (including GPT-4.1), and a model quota request was denied. Treat hosted model inference as unavailable for this project. This is a reported subscription-specific constraint, not a claim that every student subscription has the same restrictions.

**Use CPU-based XGBoost and scikit-learn for all required ML.** Train and run inference in ordinary Python, without Azure AI Foundry, Azure OpenAI, Azure Machine Learning, hosted LLMs, paid AI endpoints, GPU resources, or model deployment quotas. Generate actionable recommendations with a deterministic constrained optimizer and template-based explanations. No generative AI integration is planned, including as a stretch feature. Do not attempt to resolve the quota issue by requesting quota, switching subscriptions, regions, or paid tiers, or provisioning another AI service. Azure remains essential for the data pipeline, storage, and optional application hosting.

### Binding Azure isolation decision: a dedicated resource group

The project owner has completed Azure MCP setup and explicitly wants CarbonShift isolated from their existing AI Workflow Studio project. No CarbonShift resource group has been created yet. Use the existing Azure for Students subscription, but create a **new dedicated resource group named `rg-carbonshift-dev`** (a proposed default name) during Phase 5. The owner authorizes Codex to create this empty group after the local MVP and subscription/location checks; obtain separate explicit approval before deploying any billable or supporting resources, changing existing resources, or deleting anything. Do not create another subscription or use any AI Workflow Studio resource group, storage account, identity, network, secrets, or other project resource. Read-only subscription-level discovery is allowed for preflight; all CarbonShift resource writes must be scoped to the verified dedicated group. If group creation is blocked, preserve the local MVP and report the restriction rather than reusing an unrelated group.

---

## 1. Mission for Codex

Build **CarbonShift**, a working application that forecasts electricity-grid carbon intensity and recommends **when and in which eligible cloud region** to run flexible batch jobs to reduce estimated emissions while respecting deadlines, cost budgets, and region restrictions. The system must ingest real carbon-intensity data when credentials are available, reliably run using a bundled synthetic/demo dataset when they are not, persist processed data, train/evaluate a forecasting model, optimize schedules, and display business insights in a dashboard.

### What success looks like

1. A user can start the application locally with documented commands and sample data.
2. The dashboard displays regional carbon trends, 24-hour predictions, simulated workloads, baseline-versus-optimized emissions, projected cost impact, and recommendations.
3. The system accepts or generates jobs, chooses feasible region/start-time slots, and explains the decision using deterministic evidence.
4. The ETL pipeline can be triggered manually and on a schedule, persists raw and normalized records, and handles missing/stale API data.
5. An Azure deployment path creates a new dedicated `rg-carbonshift-dev` resource group, provisions approved minimal infrastructure via group-scoped Bicep, and deploys a scheduled Function and storage without provisioning Azure OpenAI, Foundry, or Azure ML or touching AI Workflow Studio.
6. Results are reproducible: fixed-seed simulation, tests, evaluation reports, and saved charts/tables.

**Do not** attempt live cross-region resource migration, Kubernetes operators, real-time VM power measurement, or production carbon accounting. This is a **decision-support and scheduling simulator**, not a production orchestrator.

---

## 2. Functional Scope

### MVP — required

- **Grid data ingestion:** Electricity Maps adapter; CSV/demo fallback; configurable zones and provider rate limiting.
- **Workload simulation:** Generate jobs with earliest start, deadline, runtime, region allowlist, compute profile, and estimated energy.
- **Data preparation:** Validate records; normalize UTC timestamps; deduplicate by provider/zone/time/record type; persist raw JSON and processed Parquet/CSV.
- **Forecasting:** Train non-leaking baselines and a CPU-based XGBoost regression model for hourly carbon intensity. Save predictions and evaluation metrics.
- **Scheduling engine:** Evaluate eligible time-region combinations, predict workload emissions and monetary cost, enforce constraints, and choose a feasible schedule.
- **Dashboard:** Overview, regional trends/forecast, workloads/recommendations, cost-carbon trade-offs, experiment results.
- **Cloud deployment:** Azure Functions timer and HTTP/manual trigger, Blob Storage, Application Insights (optional), configuration via environment variables, Bicep, CI.
- **Evidence:** Export experiment results as CSV and at least three charts (historical vs forecast, baseline vs optimized emissions, cost/carbon Pareto comparison).

### Stretch features — only after MVP passes

- User-adjustable carbon-vs-cost priorities and deadline strictness.
- Forecast uncertainty bands and robustness testing.
- Optional Azure Monitor utilization ingestion and calibration of energy estimates.
- Automated scheduled runs of a **demo** job after explicit user approval (not actual cloud jobs).
- Power BI / Azure SQL / Data Factory only if justified by class rubric and budget.

### Out of scope

- Automatic creation/migration of billable VMs or workloads in arbitrary regions.
- Claims of exact cloud emissions, exact regional marginal emissions, or guaranteed cost savings.
- Azure OpenAI, Microsoft Foundry, Azure Machine Learning, external hosted LLMs, generative AI integrations, and managed model endpoints (excluded from all phases).
- Enterprise authentication, multi-tenancy, Kubernetes and paid streaming infrastructure.

---

## 3. High-Level Architecture

```mermaid
flowchart TD
    EM[Electricity Maps API] --> AD[Provider Adapter]
    CSV[Historical CSV / Demo Dataset] --> AD
    AD --> ETL[Azure Functions: scheduled ETL]
    ETL --> RAW[Blob Storage: raw JSON]
    ETL --> CUR[Blob Storage: curated Parquet]
    CUR --> TRAIN[Python forecasting training job]
    TRAIN --> MODEL[Saved model + validation metrics]
    MODEL --> SCHED[Scheduling/Optimization engine]
    JOBS[Synthetic workload generator / job CSV] --> SCHED
    CUR --> SCHED
    SCHED --> REPORTS[Schedules + CSV/JSON reports]
    REPORTS --> UI[Streamlit dashboard]
    CUR --> UI
    MODEL --> UI
    ETL --> OBS[Application Insights/logging]
```

**Design choice:** Blob Storage is the durable data lake. For the MVP, Pandas + Parquet provide a small analytics layer; use Streamlit for BI rather than adding a costly warehouse. Include an optional SQL-backed analytics adapter if the course explicitly requires a database/warehouse. Use FastAPI only if a separate REST API adds value; otherwise the dashboard can directly call shared services. Favor shared Python packages over duplicate implementations.

**Important:** Azure Functions performs small scheduled ingestion jobs. ML training and Streamlit can run locally/on demand; do not run expensive model training inside a timer-triggered Function. Run training as a separate CPU-only Python command and save the resulting model artifacts to disk or Blob Storage; no managed ML service is needed.

---

## 4. Data Sources and Scientific Assumptions

### Primary: Electricity Maps

Use the latest supported **Electricity Maps API** (verify endpoint names/version from official docs at implementation time):

- Historical carbon intensity in **gCO₂eq/kWh**.
- Latest observations.
- Forecast carbon intensity when available for selected zones.
- Optional renewable-energy / carbon-free share for descriptive analytics.

Academic access is available for qualifying educational use but is **not guaranteed**, and per-zone / temporal / forecast support varies. The app must work with the demo dataset when credentials or regional coverage are unavailable. Attribute Electricity Maps as required and **do not commit or redistribute restricted raw API datasets**.

**Provider abstraction:** Define `CarbonDataProvider` with methods such as `get_history(zone, start, end)`, `get_latest(zone)`, and `get_forecast(zone, horizon_hours)`. Implement `ElectricityMapsProvider` plus `LocalCSVProvider`; optionally `WattTimeProvider` later. Handle auth, backoff, 429s, failures, timezone conversion, and source provenance inside adapters.

**Do not mix signal semantics.** Electricity Maps grid **average consumption-based carbon intensity** and WattTime **marginal operating emissions rate** are different; explicitly label the choice in the UI and avoid combining them as if interchangeable.

### Region-to-grid-zone mapping

Create `config/regions.yaml` containing **verified, configurable** mappings of Azure cloud regions to provider grid zones, plus any assumptions. A cloud region does not necessarily correspond to a single power-grid zone; do not present an approximate mapping as a fact. Start with **two or three candidate zones/representative locations with confirmed data access**. Keep Azure region labels separate from electrical grid zone identifiers; allow configurable approximate mappings for simulation.

### Cloud cost inputs

Use an illustrative user-configured `estimated_compute_cost_usd_per_hour` by region and profile in `config/cost_profiles.yaml`. Optionally integrate verified Azure Retail Prices API values later. Do not claim that fixed illustrative values represent live pricing. If region switching may incur egress, startup overhead or data residency issues, enforce or report these separately.

### Workload energy estimates

CloudWatch/Azure Monitor CPU utilization does **not** directly provide exact kWh. Estimate workload electricity use with a documented simple assumption, for example:

```text
estimated_energy_kwh = average_power_kw * runtime_hours
estimated_emissions_gco2e = estimated_energy_kwh * grid_carbon_intensity_gco2e_per_kwh
```

For a workload spanning multiple hourly time buckets:

```text
emissions_gco2e = Σ(hour_segment_energy_kwh × carbon_intensity_at_segment_gco2e_per_kwh)
```

Implement fractional-hour overlaps correctly. The power model and its limitations must be shown in the dashboard, and all outputs labeled **estimated**. If comparing cloud regions, explicitly document any region-specific power assumptions and potential uncertainty.

### Suggested normalized schemas

**carbon_observations**

| Field | Type | Notes |
|---|---|---|
| zone_id | string | provider electrical grid zone |
| observed_at_utc | timestamp | UTC, timezone-aware |
| intensity_gco2e_kwh | float | nonnegative |
| provider | string | `electricity_maps` or `demo` |
| signal_type | string | average or marginal; never mixed |
| retrieved_at_utc | timestamp | ingestion time |
| is_estimated | bool/null | provider metadata if available |

**carbon_forecasts**: `zone_id`, `issued_at_utc`, `forecast_for_utc`, `predicted_intensity_gco2e_kwh`, `model_version`, `forecast_source`, optional prediction interval.

**workloads**: `job_id`, `workload_type`, `earliest_start_utc`, `deadline_utc`, `duration_minutes`, `allowed_regions`, `power_kw`, `compute_cost_usd_per_hour`, optional `max_cost_usd`, `data_residency`, `delay_penalty`.

**scheduling_results**: `job_id`, `baseline_region`, `baseline_start_utc`, `recommended_region`, `recommended_start_utc`, `baseline_emissions_g`, `recommended_emissions_g`, `baseline_cost_usd`, `recommended_cost_usd`, `saved_emissions_g`, `cost_delta_usd`, `feasible`, `reason`, `model_version`, `forecast_issued_at_utc`.

Use typed Pydantic models and storage schema validation. Store provenance and version identifiers with every recommendation.

---

## 5. ML Forecasting

### Goal

Predict **hourly carbon intensity over the next 24 hours** for each candidate grid zone. Train using historical observations only; do not use future actuals or future provider forecasts as training features at prediction time.

### Recommended models

1. **Persistence baseline:** next-hour intensity equals the latest observed value.
2. **Seasonal baseline:** intensity at the same hour yesterday / previous week, when available.
3. **Primary ML:** `xgboost.XGBRegressor` on CPU (`tree_method="hist"`, fixed `random_state`, modest tree depth and bounded thread count). Install XGBoost as a core dependency and use scikit-learn for preprocessing, metrics, and chronological validation. Use `HistGradientBoostingRegressor` only as an explicitly documented fallback if XGBoost cannot be installed or run in the target environment.

Start with one shared model or one model per zone, depending on data coverage. Keep training small enough for a laptop; tune only a few hyperparameters against chronological validation data (e.g., depth, learning rate, number of trees). No GPU, neural networks, LLMs, hosted inference API, or managed training service. Save the XGBoost model using its native JSON/UBJ format and persist the feature order, training cutoff, model version and preprocessing metadata alongside it. Run prediction directly in Python and persist 24-hour forecast tables for the scheduler and dashboard. Pin tested compatible dependency versions in the project lockfile or requirements.

Features: hour of day (cyclical encoding), day of week, month, lagged carbon intensities (1/3/6/24 hours), rolling means/std computed strictly from past observations, and zone ID when trained jointly. Weather/renewable generation are optional only if readily accessible and aligned to the prediction timestamp.

For multi-step forecasts, either train direct horizon-specific models or implement recursive inference carefully; document the approach. Avoid a model that sees actual carbon values in later forecast hours.

### Evaluation

- Time-ordered train / validation / test split (e.g., older 70% / next 15% / most recent 15%). No random shuffle.
- Compare persistence, seasonal and ML using MAE and RMSE per region and pooled.
- Save CSV metric tables, prediction CSVs, and line plots.
- Evaluate **schedule-level savings** using only information available at the scheduling time; use actual future observations *afterward* to score schedules. This avoids look-ahead bias.
- Never assert the ML model is better unless the held-out evaluation supports it.
- If data is too short for meaningful ML, deliver baseline forecast and mark ML experiment incomplete rather than inventing accuracy.

Also support a deterministic demo forecast fixture so a class presentation works offline.

---

## 6. Carbon-Aware Scheduler

### Job constraints

For each job, consider start times at configurable intervals (default 60 minutes), candidate cloud regions, and an execution window in which the **entire runtime finishes by the deadline**. Enforce:

- Earliest start and deadline.
- Region allowlist and data-residency restrictions.
- Available regional coverage throughout the runtime (no invented future carbon values).
- Configured max cost, if present.
- Optional maximum deferral.

If no slot is feasible, return a structured `no_feasible_schedule` result and explanation. Do not silently relax constraints.

### Baseline

Baseline = run at the earliest feasible start in the job's designated default region. Calculate its emissions and cost using the **same estimation method** as the optimized candidate. Keep this baseline explicit and comparable.

### Optimization

For each feasible slot estimate:

- `emissions_gco2e` integrated over the actual run duration;
- `cost_usd` from region/profile rate × duration plus configured overhead;
- `delay_hours` and any penalty.

Default objective: **minimize emissions under hard budget/deadline constraints**. Optional UI mode: weighted normalized carbon/cost/delay. Normalize using documented fixed ranges or feasible candidate values, guarding zero-range cases; never combine grams and dollars unnormalized. Include tie-breaking rules (lower cost, earlier start, stable region order).

Examples of recommendation text:

> Schedule `job-102` in `region-b` at 03:00 UTC rather than `region-a` at 14:00 UTC. Estimated emissions decrease by 28%, with a modeled cost increase of $0.06. Assumptions: fixed power draw, illustrative compute prices and forecast carbon intensity.

This explanation must be **generated deterministically** from calculated numbers using Python string templates. No LLM calls or generative AI service. The ML forecast plus constrained optimization provides the actionable AI-driven insight; if the course specifically requires generative AI, flag that as a rubric question for the project owner rather than silently adding a hosted model.

### Experiment scenarios

Create at least 100 deterministic workloads with fixed random seed, spanning job durations, deadlines, power profiles, region constraints and urgency. Compare:

1. Immediate scheduling in preferred region (baseline).
2. Time shifting only within preferred region.
3. Region shifting only at earliest start.
4. Combined carbon-aware time + region scheduling.

Aggregate total estimated emissions, carbon reduction %, cost difference, mean scheduling delay, constraint violation count, and schedule feasibility %. Highlight any trade-offs.

---

## 7. Dashboard Requirements

Use **Streamlit** as the primary course demo/BI interface. Provide filters for region/zone, time range, workload type, experiment scenario, and carbon-vs-cost mode.

### Page A: Executive Overview

KPI cards: modeled baseline emissions, optimized emissions, estimated CO₂e avoided, estimated reduction %, modeled cost delta, jobs optimized, feasible-jobs %. Provide dated/source-labeled metrics, not fabricated live metrics.

### Page B: Grid Intelligence

Line charts: historical vs forecast carbon intensity by zone; renewable-share overlays if available. Show data freshness, provider, signal semantics, and model metrics.

### Page C: Scheduling Recommendations

Sortable jobs table and selectable job detail: baseline and selected slot, all feasibility constraints, numeric calculations, assumptions, and a clear explanation. Offer CSV download.

### Page D: Experiments & BI

Scenario comparison bars, region/time heatmap, cost-vs-carbon scatter (Pareto frontier if useful), forecast error metrics and model comparisons. Export chart images/CSV to `reports/`.

### Page E: Data & Assumptions

Explain dataset sources/license, estimated energy model, grid-to-cloud-region mapping, forecast coverage, limitations and freshness. Show demo/live mode clearly.

The dashboard must be usable without Azure credentials via included *synthetic* demo data.

---

## 8. Repo Layout

```text
carbonshift/
├── README.md
├── AGENTS.md
├── pyproject.toml
├── .env.example
├── .gitignore
├── docker-compose.yml
├── config/
│   ├── regions.yaml
│   ├── cost_profiles.yaml
│   └── app.yaml
├── src/carbonshift/
│   ├── config.py
│   ├── models.py
│   ├── ingestion/{base.py,electricity_maps.py,csv_provider.py}
│   ├── pipelines/{ingest.py,normalize.py,storage.py}
│   ├── forecasting/{features.py,baselines.py,train.py,predict.py,evaluate.py}
│   ├── scheduling/{energy.py,optimizer.py,experiments.py,explain.py}
│   ├── services/{reporting.py,workloads.py}
│   └── cli.py
├── azure_functions/
│   ├── function_app.py
│   ├── host.json
│   └── requirements.txt
├── dashboard/
│   └── app.py
├── infra/
│   ├── main.bicep
│   ├── parameters.example.json
│   └── README.md
├── scripts/
│   ├── generate_demo_data.py
│   ├── run_experiment.py
│   └── export_reports.py
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/
├── data/
│   └── demo/    # synthetic only, permitted for public repo
├── reports/      # generated output, selective artifacts tracked
├── docs/
│   ├── architecture.md
│   ├── data-dictionary.md
│   ├── assumptions.md
│   ├── model-evaluation.md
│   ├── deployment.md
│   └── demo-script.md
└── .github/workflows/ci.yml
```

Use `ruff`, `pytest`, type hints, docstrings for public interfaces, structured logging, and environment-based config. Avoid committing `.env`, provider API tokens, real provider dataset files not licensed for distribution, model caches, Azure credential files or cloud secrets.

---

## 9. Azure Implementation

### Minimal initial resources

| Service | Role | MVP? |
|---|---|---|
| Resource Group (`rg-carbonshift-dev`) | New, dedicated CarbonShift resource boundary | Yes; Codex creates it in Phase 5 |
| Azure Storage Account / Blob containers | Raw, curated, forecast, result artifacts | Yes |
| Azure Functions (supported consumption option) | Scheduled carbon ingestion + manual trigger | Yes |
| Application Insights / Azure Monitor | Logs and operational observability | Optional, configured with cost cap |
| Azure Key Vault | Protect provider API credentials | Optional; use Function app settings or managed secret references appropriately |
| Azure SQL Database | Structured BI/analytics serving | Optional |
| Azure Container Apps / Static hosting | Dashboard deployment | Optional; evaluate idle cost |
| Local Python / XGBoost (CPU) | Model training and inference; save artifacts to Blob as needed | Yes; no managed ML resources |
| Power BI | Business intelligence alternative | Stretch only |
| Azure OpenAI / Microsoft Foundry / Azure Machine Learning | Not used | Excluded |

**Do not assume Azure for Students supports any particular SKU or model quota.** Codex must inspect the actual subscription, region, permitted resource providers, quotas, SKU availability, and estimated costs before provisioning. Never silently upgrade to paid options to fix errors. The demo and deployed data pipeline must work with zero Azure AI model deployment quota. Do not provision AI resources or request model quota. If Azure Functions or Storage are blocked, document the actual restriction and preserve the local demo.

### Dedicated resource group: provisioning and verification

Use the configured Azure MCP server for read-only discovery and Azure CLI for group creation/Bicep deployment where appropriate. MCP may be running in read-only mode; keep it that way if possible and use an approved CLI execution for writes rather than weakening the MCP configuration. MCP is not a security boundary for separate CLI commands. Honor Codex's sandbox/command-approval controls and Azure RBAC. Do not store the user's subscription ID or tenant ID in tracked files.

1. Verify the authenticated subscription is the owner's intended **Azure for Students** subscription. Resolve its actual subscription ID from `az account show` or `az account list`; do not guess if there are multiple matching subscriptions. Use an explicit `--subscription` on all Azure CLI resource operations, including deployment and teardown.
2. Select a supported Azure location for low-cost storage and Functions after read-only preflight. The resource group's metadata location and resource deployment location may differ; use the same verified location by default. Document the choice. No fixed region is mandated.
3. Check whether `rg-carbonshift-dev` exists in the verified subscription. It is expected not to exist. If it already exists, inspect its tags and contents; reuse only if confirmed to be CarbonShift's own group from a previous run. Otherwise stop and ask for a distinct name; do not adopt, rename, or retag an unrelated group.
4. Create the empty group once, with project/environment tags, after the local MVP is complete. This group creation is authorized by the project owner's instruction; no billable resource deployment is authorized by that instruction alone. If resource creation permissions or Azure Policy block it, stop and report the exact blocker.
5. Verify the created group, record its name and location in `docs/deployment.md`, and use that exact group for all subsequent deployments. Keep subscription identifiers only in local or protected deployment configuration. Do not use AI Workflow Studio's resources as fallbacks or modify subscription-wide policies, quotas, or role assignments. If a resource provider registration or subscription-wide change is required, request separate approval.
6. Prepare a resource plan and estimated cost, validate the Bicep template, run a group-scoped what-if, and present the proposed changes before asking for approval to deploy. No paid/supporting resources until approved. If a service requires resources outside the group, stop and propose a compliant alternative or ask for explicit authorization; do not silently create another group.

Illustrative Bash commands (adapt to PowerShell if needed; resolve variables from the verified account and supported region before executing):

```bash
# Read-only preflight
az account show --output table
az account list --output table
# Set these shell variables using verified values; never commit them.
# AZURE_SUBSCRIPTION_ID=<verified subscription ID>
# AZURE_LOCATION=<verified supported Azure region>
AZURE_RESOURCE_GROUP=rg-carbonshift-dev
az group exists --name "$AZURE_RESOURCE_GROUP" --subscription "$AZURE_SUBSCRIPTION_ID"

# Execute only after verifying the group does not exist and Phase 5 preflight passes.
az group create --name "$AZURE_RESOURCE_GROUP" --location "$AZURE_LOCATION" \
  --subscription "$AZURE_SUBSCRIPTION_ID" --tags project=CarbonShift environment=dev
az group show --name "$AZURE_RESOURCE_GROUP" --subscription "$AZURE_SUBSCRIPTION_ID"

# Review existing resources and proposed deployment before approval.
az resource list --resource-group "$AZURE_RESOURCE_GROUP" --subscription "$AZURE_SUBSCRIPTION_ID" --output table
az deployment group what-if --resource-group "$AZURE_RESOURCE_GROUP" \
  --subscription "$AZURE_SUBSCRIPTION_ID" --template-file infra/main.bicep \
  --parameters location="$AZURE_LOCATION"

# Execute only after explicit approval of the deployment plan and estimated costs.
az deployment group create --resource-group "$AZURE_RESOURCE_GROUP" \
  --subscription "$AZURE_SUBSCRIPTION_ID" --template-file infra/main.bicep \
  --parameters location="$AZURE_LOCATION" --mode Incremental
```

The Bicep entrypoint must declare `targetScope = 'resourceGroup'`, expose a `location` parameter, and use consistent CarbonShift-specific names and tags (e.g., `project=CarbonShift`, `environment=dev`). Parameterize other required values and include them in the commands or a private parameters file. Globally unique names such as storage accounts must use a project-specific deterministic suffix and must never adopt an existing unrelated resource. Scope managed-identity RBAC to CarbonShift resources, not the entire subscription. Use incremental deployments only; inspect what-if for unexpected updates/deletions and stop if found. Keep any required CI deployment identity scoped to the dedicated resource group and obtain explicit approval before creating it.

**Teardown:** Document `az group delete --name "$AZURE_RESOURCE_GROUP" --subscription "$AZURE_SUBSCRIPTION_ID"` as an optional cleanup command, not a command to run automatically. Before any deletion, verify the exact subscription and group name, project tags and full resource inventory, warn about irreversible deletion of storage/data, and obtain explicit approval. Never delete an AI Workflow Studio group or resources. A dedicated resource group is a management/deletion boundary, not automatic billing, network, or subscription-quota isolation; both projects still share subscription credits and applicable quotas.

### Resource provisioning guidelines

- Provide a minimal group-scoped Bicep template with environment suffix, location, tags, and parameters.
- Use system-assigned managed identity and scoped RBAC where practical; never store storage-account keys in git.
- Separate `dev` from deployment artifacts; use a single low-cost environment by default.
- Document resource names, provisioning commands, pricing assumptions and teardown command.
- Configure timers, retention, telemetry and limits for low usage. Ingest at most hourly at first.
- The empty dedicated resource group is explicitly authorized; never deploy other resources without user authorization. Azure MCP access does **not** imply permission to spend money or change/delete resources.

### CI/CD

GitHub Actions should run lint + type checking if configured + unit/integration tests on PRs. Build and deployment should be a **manual workflow or protected environment**, not on every push. No service-principal secrets in source. Use OIDC federation for GitHub → Azure when supported and authorized.

### Local development

- Python virtual environment; `pip install -e '.[dev]'` or equivalent.
- Optional Azurite for local Blob emulation. File-system storage fallback for zero-dependency tests.
- `python scripts/generate_demo_data.py` to create deterministic sample data.
- `python -m carbonshift.cli ingest --provider demo`.
- `python -m carbonshift.cli train`.
- `python -m carbonshift.cli experiment --seed 42`.
- `streamlit run dashboard/app.py`.
- `pytest` and `ruff check .`.

Ensure these commands are implemented and documented; adjust names only if README and automated tests are synchronized.

---

## 10. Azure MCP with Codex

There **is** an official **Azure MCP Server** from Microsoft. It can be configured through Codex's standard MCP support (no special Azure-only Codex plugin required). Microsoft documents running it with `npx -y @azure/mcp@latest server start` and recommends Azure authentication before use.

The owner reports that Azure MCP setup is already complete. Verify the existing registration rather than reinstalling or overwriting it. For reference only, if setup is needed on another machine, the expected **Codex CLI** stdio registration form is:

```bash
az login
az account show
codex mcp add azure -- npx -y @azure/mcp@latest server start --read-only
codex mcp list
```

If CLI syntax differs in the installed Codex version, follow `codex mcp add --help` and Microsoft's current manual configuration instructions. Ensure Node.js LTS and Azure CLI are installed. Test **read-only discovery** of subscriptions/resources first. Grant only minimum required Azure permissions; the owner has authorized creation of the empty CarbonShift resource group as described in Section 9. Request explicit approval before deploying other resources, modifications, deletions or costs.

A second useful (read-only docs) MCP is:

```bash
codex mcp add microsoft-learn --url https://learn.microsoft.com/api/mcp
```

This helps Codex consult current Azure service docs. **Azure MCP is a development/operations tool, not part of CarbonShift's runtime architecture.** Do not require it for local execution, builds or tests.

Official references:

- https://learn.microsoft.com/en-us/azure/developer/azure-mcp-server/get-started
- https://github.com/microsoft/mcp/tree/main/servers/Azure.Mcp.Server
- https://github.com/mcp/com.microsoft/azure
- https://github.com/mcp/microsoftdocs/mcp

---

## 11. Configuration and Secrets

Include `.env.example` with harmless placeholders:

```dotenv
APP_ENV=local
DATA_PROVIDER=demo
STORAGE_BACKEND=filesystem
DATA_ROOT=./data
ELECTRICITY_MAPS_API_KEY=
CARBON_FORECAST_HOURS=24
SCHEDULING_STEP_MINUTES=60
DEFAULT_RANDOM_SEED=42
AZURE_RESOURCE_GROUP=rg-carbonshift-dev
AZURE_SUBSCRIPTION_ID=
AZURE_LOCATION=
AZURE_STORAGE_ACCOUNT_URL=
APPLICATIONINSIGHTS_CONNECTION_STRING=
```

Avoid binding one region mapping or paid price assumption into code. Validate configuration at startup, and provide errors that say how to fall back to demo mode.

---

## 12. Implementation Phases — execute in order

### Phase 0 — Explore and scaffold

- Inspect repository before writing files; preserve existing user code.
- Initialize Python package, configuration models, lint/tests, docs and CLI entrypoint.
- Create synthetic grid data with obvious hourly/seasonal fluctuations and fixed seed, plus workload generator.
- Include a `README` with zero-cloud startup steps.

**Exit criterion:** a fresh clone installs and executes the demo pipeline locally.

### Phase 1 — ETL & storage

- Implement data provider interface, demo CSV provider, latest compatible Electricity Maps adapter.
- Normalize timestamps/units/provider metadata; validate and deduplicate; handle missing hours without silently inventing observations.
- Persist raw JSON and curated Parquet/CSV using filesystem and optional Blob adapter.
- Test idempotent ingestion and all error paths.

**Exit criterion:** raw-to-curated pipeline runs twice without duplicate normalized rows.

### Phase 2 — Forecast and evaluation

- Implement baseline models, lag/rolling features and CPU-based XGBoost regression (document any scikit-learn fallback).
- Add time-based splits, 24-hour iterative/direct forecast, MAE/RMSE comparison, model serialization and plots.
- Publish evaluation markdown and saved CSV metrics.

**Exit criterion:** predictions are timestamp-aligned, no future leakage, and accuracy is measured on held-out dates.

### Phase 3 — Scheduler & business analysis

- Define workload validation/energy calculation.
- Implement baseline, all four scenarios, feasibility checks, cost and emission estimation.
- Add deterministic recommendation explanation and report exports.
- Test multi-hour energy integration, deadlines, restrictions, tie-breaking, missing forecasts, infeasible schedules, and zero-baseline percentage cases.

**Exit criterion:** reproducible experiment generates full comparison table and charts with zero violations of hard constraints.

### Phase 4 — Dashboard

- Implement the five pages specified above.
- Connect to saved artifacts and demo fixture; provide filters, provenance, CSV downloads and readable explanatory text.
- Avoid claiming simulated figures are observed cloud emissions.

**Exit criterion:** complete classroom demo works offline without credentials.

### Phase 5 — Azure deployment

- Inspect the authenticated Azure for Students subscription, permissions, Functions/Storage availability and costs using the already configured Azure MCP/CLI. Do not investigate or request Foundry/model quota or deploy AI resources.
- After the offline MVP passes, create and verify the dedicated `rg-carbonshift-dev` group as directed in Section 9. Do not use, modify, or share AI Workflow Studio resources.
- Generate group-scoped Bicep; validate and review what-if and costs; request explicit approval before deploying any additional resources. Provision only approved resources in the new group using incremental mode.
- Deploy scheduled ingestion to Azure Functions, store artifacts in Blob, verify logs and data.
- Keep dashboard local unless hosting is explicitly approved.

**Exit criterion:** the dedicated group is verified, all approved CarbonShift infrastructure is within that group, a real scheduled ingestion or manual trigger writes validated objects to Azure Blob, and operational instructions and scoped teardown instructions are documented. If approval or permissions block deployment, record the exact blocker and leave the offline MVP functional; do not mark cloud deployment complete.

### Phase 6 — Final polish

- CI, architecture diagram, screenshots, experiment report, limitations and reproducible demo script.
- Run all tests; make documentation reflect actual running code, not planned features.

**Exit criterion:** README commands run from a fresh clone and reports explain objective, methods, results, assumptions, and limits.

---

## 13. Test Plan & Acceptance Criteria

### Automated tests

- Unit conversion: `2.0 kWh × 150 gCO₂e/kWh = 300 gCO₂e`.
- Fractional-duration integration (e.g., 90-minute job across three hour slots) and UTC daylight-saving invariance.
- ETL: malformed payload, timestamp duplication, missing intensity, negative intensity, throttling, stale data, multiple providers.
- Forecasting: chronological split and strict no-future-data feature generation; no predictions for hours beyond available horizon without declared fallback.
- Scheduling: deadline enforcement, full-duration fit, region restrictions, max-cost, optimal slot selection, deterministic tie-breaking, infeasible status, output reproducibility.
- API/storage: mock external API and Blob; tests must not make network calls.
- Cost/carbon reporting: correct baseline comparisons, percentage guards, no numeric hallucination in descriptions.

### Acceptance checklist

- [ ] Fresh local startup is documented and works without secrets.
- [ ] Real provider can be enabled by changing configuration and adding a valid key.
- [ ] ETL raw and curated artifacts are readable and versioned.
- [ ] CPU-trained XGBoost model artifact (or documented scikit-learn fallback), 24-hour forecast and baseline evaluation files exist.
- [ ] Local demo, tests and Azure deployment configuration have no hosted model dependency, no LLM credentials, and no Foundry/Azure OpenAI/Azure ML resources.
- [ ] Four scenario outputs are saved as CSV and chart files.
- [ ] Dashboard shows provenance, freshness, assumptions, emissions/cost trade-offs.
- [ ] At least 100 seeded workloads can be evaluated reproducibly.
- [ ] Unit/integration tests and lint pass.
- [ ] `rg-carbonshift-dev` is created and verified in the intended subscription; no AI Workflow Studio resources are used or changed.
- [ ] Azure template is resource-group scoped; deployment and teardown docs use the dedicated group and verified subscription.
- [ ] No resources beyond the explicitly authorized empty group are deployed without explicit approval; no deletion occurs without separate approval.

---

## 14. Implementation Priorities and Guardrails for Codex

1. **Create working code, not just an architecture outline.** Work phase by phase, run tests and fix failures.
2. **Prefer an independently testable core.** Keep cloud SDK calls behind adapters so optimization/ML can run offline.
3. **Use classical ML only.** XGBoost on CPU is the primary model; scikit-learn supports preprocessing/evaluation and an explicitly documented fallback. Generate explanations from deterministic calculations. Never add LLM or hosted model dependencies.
4. **Do not fabricate outcomes.** Demo data may be synthetic, but always label it synthetic. Present carbon savings as estimated, not measured.
5. **Track forecast uncertainty/limitations.** A schedule optimized using predictions is not guaranteed to outperform the baseline in reality.
6. **Minimize costs.** Exclude Azure ML, Azure OpenAI and Foundry throughout; avoid Databricks, Snowflake and paid database tiers for MVP. Create only the authorized dedicated empty resource group during Phase 5; avoid any other cloud resource creation until the user explicitly approves. Keep CarbonShift and AI Workflow Studio isolated.
7. **Preserve security.** Never print or commit API tokens, subscription IDs, tenant IDs, secrets or local authentication files; ensure sample configs are safe.
8. **Ask only when absolutely blocked** by a missing credential, Azure permissions, billing consent, or an irreconcilable repo constraint. Otherwise choose a reasonable default and document it.
9. **Save artifacts for the course.** Produce architecture diagram, tables, figures and a short project demo walkthrough.
10. **Keep a task checklist.** Update `docs/implementation-status.md` as phases finish, distinguishing implemented, tested, deployed and optional features.

---

## 15. Initial Message to Give Codex

> Implement CarbonShift from `CarbonShift_Codex_Implementation_Guide.md`. First inspect the repository and create an implementation checklist. Start with Phases 0–4 (complete offline working MVP with demo datasets, tested ETL, forecasting, scheduling, reporting and Streamlit UI). Verify commands and run tests; provide short checkpoints with what works and any blockers. Use CPU-based XGBoost for forecasting, scikit-learn for evaluation, and deterministic scheduling/explanations. My Azure for Students Foundry model deployments failed and my quota request was denied; do not provision Foundry, Azure OpenAI, Azure ML, or any hosted LLM, request AI quota, or switch subscriptions to work around this. My Azure MCP setup is complete. Use it first for read-only subscription/resource capability discovery; do not reinstall it or change its configuration unnecessarily. Once the offline MVP is operational, verify my Azure for Students subscription, select a supported region, and create a new dedicated resource group named `rg-carbonshift-dev` using the scoped Azure CLI procedure in Section 9. I authorize creation of this empty group; do not use or modify the existing AI Workflow Studio resource group or any of its resources. Scope all CarbonShift infrastructure, deployments and cleanup to the verified new group. Prepare the group-scoped Bicep deployment, what-if output and cost estimate, then request my explicit approval before provisioning any additional resources or incurring costs. Request separate approval before any deletion or subscription-wide change. If creation is blocked, report why and preserve the local MVP; do not use another project’s group.

---

## 16. Source References (verify at implementation time)

- Electricity Maps API (latest): https://app.electricitymaps.com/docs
- Electricity Maps academic access: https://help.electricitymaps.com/en/articles/13168512-academic-data-access-and-availability
- WattTime API plans: https://watttime.org/docs-dev/data-plans/
- Official Azure MCP getting started: https://learn.microsoft.com/en-us/azure/developer/azure-mcp-server/get-started
- Azure MCP source: https://github.com/microsoft/mcp
- Microsoft Learn MCP: https://github.com/mcp/microsoftdocs/mcp
- Azure Functions pricing: https://azure.microsoft.com/en-us/pricing/details/functions/

**Reminder:** Service capabilities, pricing, licenses, API paths and supported Azure regions can change. Verify current official documentation before integrating and deploying.
