"""CarbonShift's offline-first Streamlit dashboard."""
import hashlib
import json
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from carbonshift.artifacts import load_forecast, load_metadata
from carbonshift.config import load_settings
from carbonshift.experiments import current_recommendations, summarize
from carbonshift.scheduling import reduction_pct
from carbonshift.workloads import read_jobs
from dashboard.workspace import login_page, upload_page

PAGES = [
    "Overview", "Grid Intelligence", "Recommendations", "Experiments", "Machine Learning Overview",
    "Data & Assumptions", "Login", "Data Upload",
]
SCENARIOS = {
    "baseline": "Baseline",
    "time_only": "Time shift",
    "region_only": "Region shift",
    "combined": "Time + region",
}


@st.cache_data
def csv(path: str, updated: int) -> pd.DataFrame:
    return pd.read_csv(path)


def read(report: Path, name: str) -> pd.DataFrame:
    path = report / f"{name}.csv"
    return csv(str(path), path.stat().st_mtime_ns)


def download(table: pd.DataFrame, label: str, file_name: str):
    st.download_button(label, table.to_csv(index=False).encode(), file_name, "text/csv")


def render_summary(results: pd.DataFrame):
    totals = summarize(results, "recommended_emissions_g").set_index("scenario")
    start = totals.loc["baseline", "estimated_emissions_g"]
    result = totals.loc["combined"]
    end = result.estimated_emissions_g
    reduction = reduction_pct(start, end) if pd.notna(start) and pd.notna(end) else None
    optimized = results[(results.scenario == "combined") & results.feasible]
    changed = int((
        optimized.recommended_region.ne(optimized.baseline_region)
        | optimized.recommended_start_utc.ne(optimized.baseline_start_utc)
    ).sum())
    estimates = [
        ("Baseline", f"{start / 1000:.2f} kg" if pd.notna(start) else "—"),
        ("Optimized", f"{end / 1000:.2f} kg" if pd.notna(end) else "—"),
        ("CO₂e avoided", f"{(start - end) / 1000:+.2f} kg" if reduction is not None else "—"),
        ("Reduction", f"{reduction:+.1f}%" if reduction is not None else "—"),
        ("Cost delta (USD)", f"{result.cost_delta_usd:+.3f}" if pd.notna(result.cost_delta_usd) else "—"),
        ("Jobs rescheduled", str(changed)),
    ]
    for column, (name, value) in zip(st.columns(3) + st.columns(3), estimates, strict=True):
        column.metric(name, value, border=True)
    st.caption(
        f"{int(result.paired_jobs)} jobs were comparable across all four policies. "
        f"The combined policy found feasible slots for {int(result.feasible_jobs)} out of "
        f"{int(result.jobs)} jobs ({result.feasibility_pct:.1f}%)."
    )
    st.subheader("Estimated outcomes by policy")
    display = totals.rename(index=SCENARIOS).rename_axis("Policy")
    chart = display.reset_index().assign(emissions_kg=display.estimated_emissions_g.to_numpy() / 1000)
    st.altair_chart(alt.Chart(chart).mark_bar(color="#008475").encode(
        x=alt.X("emissions_kg:Q", title="Estimated kg CO₂e"),
        y=alt.Y("Policy:N", sort=list(SCENARIOS.values()), title=None),
        tooltip=["Policy:N", alt.Tooltip("emissions_kg:Q", title="Estimated kg CO₂e", format=".2f")],
    ).properties(height=160), width="stretch")
    columns = {
        "paired_jobs": "Paired jobs", "feasibility_pct": "Feasible (%)",
        "estimated_emissions_g": "Estimated g CO₂e", "estimated_cost_usd": "Estimated USD",
        "mean_delay_hours": "Mean delay (h)",
    }
    st.dataframe(display[list(columns)].rename(columns=columns).round(3), width="stretch")


def grid_page(report: Path, metadata: dict, zones: list[str]):
    forecast = load_forecast(report)
    history = read(report, "history")
    history["observed_at_utc"] = pd.to_datetime(history.observed_at_utc, utc=True)
    days = st.slider("History window (days)", 1, 56, 3)
    recent = history[history.observed_at_utc >= history.observed_at_utc.max() - pd.Timedelta(days=days)]
    past = recent.rename(columns={"observed_at_utc": "time", "intensity_gco2e_kwh": "intensity"})
    future = forecast.rename(columns={"forecast_for_utc": "time", "predicted_intensity_gco2e_kwh": "intensity"})
    series = pd.concat([
        past[["zone_id", "time", "intensity"]].assign(series="Historical"),
        future[["zone_id", "time", "intensity"]].assign(series="Forecast"),
    ])
    series = series[series.zone_id.isin(zones)]
    st.altair_chart(alt.Chart(series).mark_line().encode(
        x=alt.X("time:T", title="Time (UTC)", scale=alt.Scale(type="utc")),
        y=alt.Y("intensity:Q", title="g CO₂e / kWh"),
        color=alt.Color("zone_id:N", title="Grid zone"),
        strokeDash=alt.StrokeDash("series:N", title="Series", scale=alt.Scale(
            domain=["Historical", "Forecast"], range=[[1, 0], [5, 3]],
        )),
        tooltip=["zone_id:N", "series:N", "time:T", alt.Tooltip("intensity:Q", format=".1f")],
    ).properties(height=340), width="stretch")
    st.caption("Hourly average consumption-based lifecycle grid intensity.")
    st.dataframe(pd.DataFrame([
        {
            "Grid zone": zone, "Method": details["method"], "Latest observation UTC": details["training_cutoff"],
            "Historical samples": details["observed_samples"],
        }
        for zone, details in metadata["zones"].items() if zone in zones
    ]), hide_index=True, width="stretch")
    st.subheader("Held-out forecast accuracy")
    metrics = read(report, "forecast_metrics")
    if metrics.empty:
        st.info("There is too little historical coverage for comparable XGBoost accuracy metrics.")
    else:
        st.dataframe(metrics[metrics.zone_id.isin(zones + ["pooled"])].round(2), hide_index=True, width="stretch")
        download(metrics, "Download forecast metrics", "forecast_metrics.csv")


def recommendations_page(results: pd.DataFrame, scenario: str):
    selected = results[results.scenario == scenario]
    if selected.empty:
        st.info("No workloads match these filters.")
        return
    view = {
        "job_id": "Job", "workload_type": "Profile", "status": "Status",
        "baseline_region": "Baseline", "recommended_region": "Recommended region",
        "recommended_start_utc": "Start (UTC)", "recommended_emissions_g": "Estimated g CO₂e",
        "recommended_cost_usd": "Estimated USD",
    }
    st.dataframe(selected[list(view)].rename(columns=view), hide_index=True, width="stretch")
    job = st.selectbox("Inspect a workload", selected.job_id)
    record = selected.set_index("job_id").loc[job]
    st.write(record.reason)
    st.dataframe(pd.DataFrame([
        {"Slot": "Baseline", "Region": record.baseline_region, "Start UTC": record.baseline_start_utc,
         "Estimated g CO₂e": record.baseline_emissions_g, "Estimated USD": record.baseline_cost_usd},
        {"Slot": "Recommendation", "Region": record.recommended_region, "Start UTC": record.recommended_start_utc,
         "Estimated g CO₂e": record.recommended_emissions_g, "Estimated USD": record.recommended_cost_usd},
    ]), hide_index=True, width="stretch")
    with st.expander("Constraints and calculation", expanded=True):
        details = {
            "Earliest UTC": record.earliest_start_utc, "Deadline UTC": record.deadline_utc,
            "Runtime (min)": record.duration_minutes, "Allowlist": record.allowed_regions.replace("|", ", "),
            "Residency": record.data_residency, "Cost limit (USD)": record.max_cost_usd,
            "Maximum deferral (min)": record.max_deferral_minutes, "Power (kW)": record.power_kw,
            "Estimated energy (kWh)": record.energy_kwh, "Forecast issued UTC": record.forecast_issued_at_utc,
            "Model version": record.model_version,
        }
        st.table(pd.DataFrame(
            [{"Input": label, "Value": "—" if pd.isna(value) else str(value)} for label, value in details.items()]
        ))
    download(selected, "Download recommendations", "recommendations.csv")


def experiments_page(report: Path, scenario: str, zones: list[str], frontier: pd.DataFrame, results: pd.DataFrame):
    summary = read(report, "scenario_summary")
    st.caption("Schedules are selected from historical forecasts and scored afterward using held-out grid data.")
    if summary.estimated_emissions_g.notna().any():
        st.bar_chart(summary.assign(policy=summary.scenario.map(SCENARIOS)).set_index("policy")[
            "estimated_emissions_g"
        ].rename("Estimated g CO₂e"), color="#008475")
    else:
        st.info("A matched holdout experiment requires more historical coverage.")
    st.dataframe(summary.round(3), hide_index=True, width="stretch")
    download(summary, "Download comparison table", "scenario_summary.csv")
    chosen = results[(results.scenario == scenario) & results.feasible]
    if not chosen.empty:
        heat = chosen.assign(hour=pd.to_datetime(chosen.recommended_start_utc, utc=True).dt.hour)
        st.subheader(f"Workload starts · {SCENARIOS[scenario]}")
        st.altair_chart(alt.Chart(heat).mark_rect().encode(
            x=alt.X("hour:O", title="Hour (UTC)"), y=alt.Y("recommended_region:N", title="Cloud region"),
            color=alt.Color("count():Q", title="Jobs", scale=alt.Scale(scheme="tealblues")),
            tooltip=["hour:O", "recommended_region:N", "count():Q"],
        ), width="stretch")
    st.subheader("Per-job cost and carbon frontier")
    points = frontier[frontier.job_id.isin(results.job_id)]
    if not points.empty:
        st.altair_chart(alt.Chart(points).mark_circle(size=62, opacity=.65).encode(
            x=alt.X("cost_usd:Q", title="Illustrative compute cost (USD)"),
            y=alt.Y("emissions_g:Q", title="Estimated emissions (g CO₂e)"),
            color=alt.Color("region:N", title="Cloud region"),
            tooltip=["job_id:N", "region:N", "cost_usd:Q", "emissions_g:Q", "delay_hours:Q"],
        ).properties(height=320), width="stretch")
    metrics = read(report, "forecast_metrics")
    st.subheader("Model comparison")
    st.dataframe(metrics[metrics.zone_id.isin(zones + ["pooled"])].round(2), hide_index=True, width="stretch")
    with st.expander("Download figures"):
        for name in ["historical_vs_forecast", "baseline_vs_optimized", "cost_carbon_pareto"]:
            path = report / f"{name}.png"
            if path.exists():
                st.download_button(name.replace("_", " ").title(), path.read_bytes(), path.name, "image/png")


def assumptions_page(settings, metadata: dict):
    st.subheader("Data provenance")
    st.write(
        "Synthetic demo data uses deterministic hourly profiles. Live ingestion uses Electricity Maps v5 hourly "
        "flow-traced lifecycle carbon intensity, subject to your account's access and terms."
    )
    st.markdown("[Electricity Maps methodology and API](https://app.electricitymaps.com/docs/reference/sustainability/carbon-intensity)")
    for message in metadata.get("warnings", []):
        st.warning(message)
    st.subheader("Cloud regions and grid proxies")
    st.dataframe(pd.DataFrame([{"Cloud region": name, **region.model_dump()}
                               for name, region in settings.regions.items()]), hide_index=True, width="stretch")
    st.subheader("Energy, cost and coverage")
    st.write(
        "We multiply fixed job power by runtime, then multiply each hour's energy by that hour's grid intensity. "
        "The same draw is used across regions. Costs use illustrative rates and startup overhead. Network egress, "
        "facility overhead, hardware variation and transmission constraints are outside this model."
    )
    st.write(
        f"Forecasts cover {metadata['forecast_hours']} hours. A gap in forecast coverage makes a slot infeasible. "
        "The figures describe scheduling estimates. Differences between predicted and realized grid intensity "
        "can change the outcome."
    )
    st.json(metadata, expanded=False)


def machine_learning_page(report: Path):
    comparisons = {
        "linear_regression": ("Linear Regression", "A simple baseline that fits one linear relationship."),
        "random_forest": ("Random Forest", "Averages independently trained trees to model nonlinear patterns."),
        "xgboost": ("Gradient Boosting (XGBoost)", "Adds trees sequentially to correct earlier prediction errors."),
    }
    st.caption("All three models forecast the same 24-hour windows using the same chronological split.")
    columns = st.columns(3)
    for column, (label, detail) in zip(columns, comparisons.values(), strict=True):
        with column:
            with st.container(border=True):
                st.markdown(f"**{label}**")
                st.write(detail)

    st.subheader("Held-out comparison")
    if not (report / "model_comparison.csv").is_file():
        st.info("Run the training command to generate a comparison for this dataset.")
        return
    data = read(report, "model_comparison")
    pooled = data[data.zone_id == "pooled"].set_index("model")
    if pooled.empty:
        st.info("This dataset has too little history for a three-model comparison.")
        return
    labels = {key: value[0] for key, value in comparisons.items()}
    zones = ["pooled", *sorted(set(data.zone_id) - {"pooled"})]
    scope = st.selectbox("Evaluation scope", zones,
                         format_func=lambda value: "All evaluated zones" if value == "pooled" else value)
    metrics = (data[data.zone_id == scope].assign(model=lambda frame: frame.model.map(labels))
               .rename(columns={"model": "Model", "samples": "Targets", "mae": "MAE", "rmse": "RMSE"}))
    st.dataframe(metrics[["Model", "Targets", "MAE", "RMSE"]].round(2), hide_index=True, width="stretch")
    st.caption("Mean absolute error (MAE) and root mean squared error (RMSE) are in g CO₂e/kWh. Lower is better.")
    download(data, "Download model comparison", "model_comparison.csv")

    st.subheader("Why we chose Gradient Boosting")
    best = pooled.mae.idxmin()
    boosted = pooled.loc["xgboost"]
    if best == "xgboost":
        st.write(f"XGBoost had the lowest pooled MAE at {boosted.mae:.2f} g CO₂e/kWh on this dataset.")
    else:
        leader = pooled.loc[best]
        st.write(
            f"{labels[best]} led this dataset on pooled MAE at {leader.mae:.2f} g CO₂e/kWh. "
            f"XGBoost reached {boosted.mae:.2f} g CO₂e/kWh."
        )
    st.write(
        "The scheduler uses CPU XGBoost because its shallow boosted trees can learn interactions "
        "between hour of day and recent intensity. Its native model export keeps forecasts reproducible. "
        "We track all three models so that the choice can be reassessed when the data changes."
    )


def main():
    st.set_page_config(page_title="CarbonShift", page_icon="⚡", layout="wide")
    settings = load_settings()
    with st.sidebar:
        st.title("CarbonShift")
        page = st.radio("Navigate", PAGES, label_visibility="collapsed")
    if page == "Login":
        st.title(page)
        login_page(settings)
        return
    if page == "Data Upload":
        st.title(page)
        upload_page(settings)
        return

    available = [name for name in ("demo", "live") if (settings.report_root / name / "experiment.json").exists()]
    if not available:
        st.title("CarbonShift")
        st.info("Run ingest, train and experiment to build the dashboard evidence. See README.md.")
        return
    with st.sidebar:
        source = st.selectbox("Dataset", available, index=available.index("live") if "live" in available
                              and settings.provider == "electricity_maps" else 0,
                              format_func=lambda value: "Synthetic demo" if value == "demo" else "Electricity Maps")
        report = settings.report_root / source
        metadata = load_metadata(report)
        experiment = json.loads((report / "experiment.json").read_text(encoding="utf-8"))
        selected_regions = st.multiselect("Cloud regions", list(settings.regions), default=list(settings.regions))
        zones = sorted({settings.regions[key].zone for key in selected_regions} & metadata["zones"].keys())
        if page in {"Overview", "Recommendations", "Experiments"}:
            profiles = st.multiselect("Workload profiles", list(settings.profiles), default=list(settings.profiles))
            mode = st.selectbox("Optimization objective", ["carbon", "balanced"], format_func={
                "carbon": "Lowest emissions", "balanced": "Balance carbon, cost and delay",
            }.get)
            scenario = st.selectbox(
                "Scheduling policy", list(SCENARIOS), index=3, format_func=SCENARIOS.get,
            ) if page != "Overview" else "combined"
    st.title("Scheduling overview" if page == "Overview" else page)
    issue = pd.Timestamp(metadata["issue"]).strftime("%d %b %Y · %H:%M UTC")
    st.caption(f"{'Synthetic demo' if source == 'demo' else 'Electricity Maps'}  ·  Forecast issued {issue}")
    if page == "Grid Intelligence":
        grid_page(report, metadata, zones)
        return
    if page == "Data & Assumptions":
        assumptions_page(settings, metadata)
        return
    if page == "Machine Learning Overview":
        machine_learning_page(report)
        return
    if experiment["forecast_sha256"] != hashlib.sha256((report / "forecast.csv").read_bytes()).hexdigest():
        st.warning("The forecast changed. Run the experiment command to refresh schedules.")
        return
    results = read(report, "recommendations")
    frontier = read(report, "pareto_candidates")
    if mode == "balanced":
        jobs = None
        if experiment["uses_custom_jobs"]:
            # Preserve custom job constraints when changing the objective.
            jobs = read_jobs(report / "recommendations.csv", scenario="baseline")
        results, frontier = current_recommendations(
            settings, report, experiment["seed"], experiment["current_jobs"], mode="balanced", jobs=jobs,
        )
    results = results[results.workload_type.isin(profiles) & results.default_region.isin(selected_regions)]
    if page == "Overview":
        if results.empty:
            st.info("No workloads match these filters.")
        else:
            render_summary(results)
    elif page == "Recommendations":
        recommendations_page(results, scenario)
    else:
        experiments_page(report, scenario, zones, frontier, results)


if __name__ == "__main__":
    main()
