# CarbonShift

CarbonShift forecasts hourly grid carbon intensity and recommends when and where eligible batch workloads can run. It estimates emissions and compute cost under workload timing, residency, budget and region constraints.

[Open the public CarbonShift dashboard](https://carbonshift-dev-fdu3lowyn4egs.azurewebsites.net/)

## Run locally

Use Python 3.12 or 3.13 from the repository root. The bundled synthetic forecasts, schedules and evidence make the dashboard available before regenerating data.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e '.[dev,azure]'
streamlit run dashboard/app.py
```

On macOS or Linux, use `python3 -m venv .venv` and `source .venv/bin/activate`. The dashboard listens on localhost port 8501. A containerized demo is available with `docker compose up --build`.

To regenerate the demo and 120-workload study, run these commands with the environment active.

```powershell
python scripts/generate_demo_data.py
python -m carbonshift.cli ingest --provider demo
python -m carbonshift.cli train
python -m carbonshift.cli experiment --seed 42
python -m pytest -q
ruff check .
```

Supply a workload file with `python -m carbonshift.cli experiment --jobs data/demo/jobs.csv`. This uses the supplied jobs for current recommendations and runs the same seeded holdout experiment. See the [data dictionary](docs/data-dictionary.md) for fields.

## Accounts, CSV uploads, and model comparison

Open **Login**, select **Create an account**, and enter a username, an email address, and a password of at least 12 characters. Use those three fields to sign in. **Data Upload** accepts UTF-8 CSVs up to 5 MB and shows a confirmation, the account's upload history, and a table preview. Local workspaces save files under `data/dashboard-data/`. The Azure option uses a private Blob container and invite-based account creation. [Azure workspace configuration](docs/dashboard-hosting.md#enable-the-private-workspace)

**Machine Learning Overview** compares Linear Regression, Random Forest, and Gradient Boosting (XGBoost) on shared 24-hour holdouts. Run `python -m carbonshift.cli train` to regenerate the table. [Forecast evaluation](docs/model-evaluation.md)

## Ingest real grid data

Copy `.env.example` to `.env`. Set `DATA_PROVIDER=electricity_maps` and add a valid `ELECTRICITY_MAPS_API_KEY`. Run the ingest command without a provider override, then repeat training and the experiment. Select **Electricity Maps** when a live report exists. Zone access depends on your key. Valid live zones are retained when coverage is partial. If all live zones fail or are stale, a source-labeled synthetic fallback runs by default. Set `FALLBACK_TO_DEMO=false` to return an error instead. Generated live files stay local and Git-ignored. [Electricity Maps API v5](https://app.electricitymaps.com/docs/reference/sustainability/carbon-intensity)

## Evaluation

On 576 held-out synthetic targets, XGBoost's pooled MAE was **18.01 g CO₂e/kWh**, versus **22.14** for the seasonal baseline and **56.96** for persistence. In the scheduling study, 96 of 120 jobs were comparable across all four policies. Combined time and region shifting reduced estimated emissions from **17.55 kg to 13.98 kg (20.3%)** on those jobs, with a modeled **$0.47** cost increase. The combined policy found feasible slots for **113 of 120** jobs. The audit found zero hard-constraint violations.

The [evaluation report](docs/model-evaluation.md) documents the holdout procedure. [Forecast metrics](reports/demo/forecast_metrics.csv), [scenario results](reports/demo/scenario_summary.csv), [charts](reports/demo), and [dashboard screenshots](docs/screenshots) are bundled.

## Azure

The ingestion Function and private Blob Storage are deployed to `rg-carbonshift-dev` in **North Central US** under **Azure for Students**. The public Streamlit dashboard runs on Free App Service in **Sweden Central** within the same resource group and serves the bundled synthetic reports. CPU forecasting runs locally. [Cloud verification](docs/azure-verification.md) · [Dashboard hosting](docs/dashboard-hosting.md) · [Deployment and cleanup](docs/deployment.md)

[Architecture](docs/architecture.md) · [Data dictionary](docs/data-dictionary.md) · [Assumptions and deviations](docs/assumptions.md) · [Classroom walkthrough](docs/demo-script.md)
