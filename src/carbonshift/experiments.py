"""Build current recommendations and score holdout schedules against later actuals."""
import hashlib
from dataclasses import asdict
from pathlib import Path

import pandas as pd

from carbonshift.artifacts import load_forecast, load_metadata
from carbonshift.config import Settings
from carbonshift.models import Workload
from carbonshift.scheduling import (
    SCENARIOS,
    HourGrid,
    Mode,
    Slot,
    candidate_slots,
    explain,
    frame_grid,
    integrate,
    pareto,
    reduction_pct,
    schedule,
)
from carbonshift.storage import json_bytes
from carbonshift.workloads import simulate


def violates(job: Workload, slot: Slot, settings: Settings, grid: HourGrid) -> bool:
    """Audit the selected slot independently of optimizer filtering."""
    region = settings.regions[slot.region]
    elapsed = (slot.end_utc - slot.start_utc).total_seconds() / 60
    deferral = (slot.start_utc - job.earliest_start_utc).total_seconds() / 60
    return bool(
        deferral < 0 or slot.end_utc > job.deadline_utc or elapsed != job.duration_minutes
        or deferral % settings.scheduling_step_minutes
        or slot.region not in job.allowed_regions
        or (job.data_residency and region.residency != job.data_residency)
        or (job.max_cost_usd is not None and slot.cost_usd > job.max_cost_usd + 1e-10)
        or (job.max_deferral_minutes is not None and deferral > job.max_deferral_minutes)
        or integrate(grid.get(region.zone, {}), slot.start_utc, slot.end_utc, job.power_kw) is None
    )


def analyze(
    settings: Settings, jobs: list[Workload], issued: pd.Timestamp, projected: HourGrid,
    versions: dict[str, str], provider: str, observed: HourGrid | None = None, mode: Mode = "carbon",
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Export every policy outcome with provenance and a per-job cost-carbon frontier."""
    decisions, points = [], []
    for job in jobs:
        slots = candidate_slots(job, settings, projected)
        policies = schedule(job, slots, mode)
        baseline = policies["baseline"]
        points.extend({"job_id": job.job_id, **asdict(slot)} for slot in pareto(slots))
        for policy, slot in policies.items():
            zone = settings.regions[slot.region].zone if slot else None
            actual = None
            if zone and observed is not None:
                actual = integrate(observed.get(zone, {}), slot.start_utc, slot.end_utc, job.power_kw)
            decisions.append({
                **job.model_dump(exclude={"allowed_regions"}),
                "allowed_regions": "|".join(sorted(job.allowed_regions)),
                "forecast_issued_at_utc": issued, "provider": provider, "mode": mode, "scenario": policy,
                "status": "feasible" if slot else "no_feasible_schedule",
                "feasible": slot is not None,
                "violation": violates(job, slot, settings, projected) if slot else False,
                "model_version": versions.get(zone), "zone_id": zone,
                "baseline_model_version": versions.get(settings.regions[job.default_region].zone) if baseline else None,
                "baseline_region": baseline.region if baseline else None,
                "baseline_start_utc": baseline.start_utc if baseline else None,
                "baseline_emissions_g": baseline.emissions_g if baseline else None,
                "baseline_cost_usd": baseline.cost_usd if baseline else None,
                "recommended_region": slot.region if slot else None,
                "recommended_start_utc": slot.start_utc if slot else None,
                "recommended_end_utc": slot.end_utc if slot else None,
                "recommended_emissions_g": slot.emissions_g if slot else None,
                "recommended_cost_usd": slot.cost_usd if slot else None,
                "saved_emissions_g": baseline.emissions_g - slot.emissions_g if baseline and slot else None,
                "cost_delta_usd": slot.cost_usd - baseline.cost_usd if baseline and slot else None,
                "delay_hours": slot.delay_hours if slot else None,
                "actual_scored_emissions_g": actual,
                "energy_kwh": job.power_kw * job.duration_minutes / 60,
                "reason": explain(job, baseline, slot),
            })
    return pd.DataFrame(decisions), pd.DataFrame(
        points, columns=["job_id", "region", "start_utc", "end_utc", "emissions_g", "cost_usd", "delay_hours"]
    )


def summarize(rows: pd.DataFrame, emissions_column: str) -> pd.DataFrame:
    """Score emissions/cost on one common cohort and feasibility on all jobs."""
    pivot = rows.pivot(index="job_id", columns="scenario", values=emissions_column)
    cohort = pivot.reindex(columns=SCENARIOS).dropna().index
    scoring = rows[rows.job_id.isin(cohort)]
    base = scoring[scoring.scenario == "baseline"]
    baseline_emissions = base[emissions_column].sum(min_count=1)
    baseline_cost = base.recommended_cost_usd.sum(min_count=1)
    summary = []
    for scenario in SCENARIOS:
        all_jobs = rows[rows.scenario == scenario]
        paired = scoring[scoring.scenario == scenario]
        emissions = paired[emissions_column].sum(min_count=1)
        cost = paired.recommended_cost_usd.sum(min_count=1)
        summary.append({
            "scenario": scenario, "jobs": len(all_jobs), "paired_jobs": len(cohort),
            "feasible_jobs": int(all_jobs.feasible.sum()), "feasibility_pct": all_jobs.feasible.mean() * 100,
            "estimated_emissions_g": emissions,
            "estimated_reduction_pct": reduction_pct(baseline_emissions, emissions)
            if pd.notna(emissions) else None,
            "estimated_cost_usd": cost, "cost_delta_usd": cost - baseline_cost,
            "mean_delay_hours": all_jobs.delay_hours.mean(), "constraint_violations": int(all_jobs.violation.sum()),
            "scoring": "held-out grid observations" if emissions_column.startswith("actual") else "forecast",
        })
    return pd.DataFrame(summary)


def current_recommendations(
    settings: Settings, report: Path, seed: int, count: int, mode: Mode = "carbon",
    jobs: list[Workload] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    frame = load_forecast(report)
    issue = frame.issued_at_utc.iloc[0]
    return analyze(
        settings, jobs if jobs is not None else simulate(settings, issue, count, seed), issue,
        frame_grid(frame, "forecast_for_utc", "predicted_intensity_gco2e_kwh"),
        frame.groupby("zone_id").model_version.first().to_dict(), frame.provider.iloc[0], mode=mode,
    )


def run_experiment(
    settings: Settings, report: Path, seed: int, count: int, jobs: list[Workload] | None = None,
) -> Path:
    """Generate a current schedule report and a separate frozen holdout experiment."""
    report_meta = load_metadata(report)
    current, frontier = current_recommendations(settings, report, seed, count, jobs=jobs)
    current.to_csv(report / "recommendations.csv", index=False)
    frontier.to_csv(report / "pareto_candidates.csv", index=False)
    summarize(current, "recommended_emissions_g").to_csv(report / "current_summary.csv", index=False)

    holdout = load_forecast(report, "forecast_predictions.csv")
    provider = report_meta["provider"]
    batches = []
    origins = dict(tuple(holdout.groupby("issued_at_utc")))
    for index, (issue, frame) in enumerate(origins.items()):
        batch_count = count // len(origins) + int(index < count % len(origins))
        if not batch_count:
            continue
        simulated = simulate(settings, issue, batch_count, seed + index)
        simulated = [job.model_copy(update={"job_id": f"day-{index + 1:02d}-{job.job_id}"}) for job in simulated]
        outcomes, _ = analyze(
            settings, simulated, issue, frame_grid(frame, "forecast_for_utc", "xgboost"),
            frame.groupby("zone_id").model_version.first().to_dict(), provider,
            observed=frame_grid(frame, "forecast_for_utc", "actual"),
        )
        batches.append(outcomes)
    results = pd.concat(batches, ignore_index=True) if batches else current.iloc[0:0]
    results.to_csv(report / "schedules.csv", index=False)
    summary = summarize(results, "actual_scored_emissions_g")
    summary.to_csv(report / "scenario_summary.csv", index=False)
    (report / "experiment.json").write_bytes(json_bytes({
        "seed": seed, "jobs": count, "current_jobs": int(current.job_id.nunique()),
        "uses_custom_jobs": jobs is not None, "provider": provider,
        "holdout_origins": len(batches), "holdout_completed": bool(batches),
        "forecast_sha256": hashlib.sha256((report / "forecast.csv").read_bytes()).hexdigest(),
    }))
    from carbonshift.reporting import schedule_figures

    schedule_figures(report, summary, frontier, provider)
    return report
