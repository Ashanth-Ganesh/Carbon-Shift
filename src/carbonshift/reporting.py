"""Static reproducible reporting for the dashboard and course evidence."""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd


def forecast_figure(report: Path) -> None:
    history = pd.read_csv(report / "history.csv", parse_dates=["observed_at_utc"])
    predictions = pd.read_csv(report / "forecast.csv", parse_dates=["forecast_for_utc"])
    zones = sorted(predictions.zone_id.unique())
    fig, axes = plt.subplots(len(zones), 1, figsize=(10, 2.65 * len(zones)), squeeze=False, layout="constrained")
    for axis, zone in zip(axes[:, 0], zones, strict=True):
        past = history.loc[history.zone_id == zone].tail(72)
        future = predictions.loc[predictions.zone_id == zone]
        axis.plot(past.observed_at_utc, past.intensity_gco2e_kwh, label="Historical", color="#334155")
        axis.plot(future.forecast_for_utc, future.predicted_intensity_gco2e_kwh, "--",
                  label="Forecast", color="#008475")
        axis.set(title=zone, ylabel="gCO₂e/kWh")
        axis.legend(loc="upper left", frameon=False, ncol=2)
        axis.grid(axis="y", alpha=.2)
    fig.suptitle(f"Historical carbon intensity and forecast · {predictions.provider.iloc[0]} source")
    fig.savefig(report / "historical_vs_forecast.png", dpi=140)
    plt.close(fig)


def schedule_figures(report: Path, summary: pd.DataFrame, frontier: pd.DataFrame, provider: str) -> None:
    fig, axis = plt.subplots(figsize=(9, 4.2), layout="constrained")
    if summary.estimated_emissions_g.notna().any():
        labels = ["Baseline", "Time only", "Region only", "Time + region"]
        bars = axis.bar(labels, summary.estimated_emissions_g / 1000,
                        color=["#526278", "#3b819a", "#328e87", "#067458"])
        axis.bar_label(bars, fmt="%.2f", padding=4)
        axis.margins(y=.16)
    else:
        axis.text(.5, .5, "Insufficient matched held-out observations", ha="center", transform=axis.transAxes)
    axis.set(title=f"Estimated emissions on the common holdout cohort · {provider}",
             ylabel="kg CO₂e (modeled power × held-out grid intensity)")
    axis.grid(axis="y", alpha=.2)
    fig.savefig(report / "baseline_vs_optimized.png", dpi=140)
    plt.close(fig)

    fig, axis = plt.subplots(figsize=(9, 5), layout="constrained")
    for region, frame in frontier.groupby("region"):
        axis.scatter(frame.cost_usd, frame.emissions_g, alpha=.55, s=22, label=region)
    if not frontier.empty:
        axis.legend(title="Cloud region", frameon=False)
    else:
        axis.text(.5, .5, "No feasible candidates", ha="center", transform=axis.transAxes)
    axis.set(title=f"Per-job Pareto-efficient slots · {provider} forecast",
             xlabel="Illustrative cost (USD)", ylabel="Estimated emissions (g CO₂e)")
    axis.grid(alpha=.2)
    fig.savefig(report / "cost_carbon_pareto.png", dpi=140)
    plt.close(fig)
