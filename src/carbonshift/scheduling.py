"""Deterministic scheduling over time and cloud-region candidates."""
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

import pandas as pd

from carbonshift.config import Settings
from carbonshift.models import Workload, hour_floor

SCENARIOS = ("baseline", "time_only", "region_only", "combined")
Mode = Literal["carbon", "balanced"]
HourGrid = dict[str, dict[datetime, float]]


@dataclass(frozen=True)
class Slot:
    region: str
    start_utc: datetime
    end_utc: datetime
    emissions_g: float
    cost_usd: float
    delay_hours: float


def integrate(grid: dict[datetime, float], start: datetime, end: datetime, power_kw: float) -> float | None:
    """Integrate fixed power over UTC buckets intersecting the execution interval."""
    cursor, end, emissions = start.astimezone(UTC), end.astimezone(UTC), 0.0
    while cursor < end:
        hour = hour_floor(cursor)
        if hour not in grid:
            return None
        boundary = min(hour + timedelta(hours=1), end)
        emissions += power_kw * ((boundary - cursor).total_seconds() / 3600) * grid[hour]
        cursor = boundary
    return emissions


def candidate_slots(job: Workload, settings: Settings, grid: HourGrid) -> list[Slot]:
    """Return all slots that satisfy hard workload and coverage constraints."""
    if job.workload_type not in settings.profiles:
        raise ValueError(f"Unknown workload type {job.workload_type!r} for {job.job_id}.")
    unknown = job.allowed_regions - settings.regions.keys()
    if unknown:
        raise ValueError(f"Unknown regions for {job.job_id}: {', '.join(sorted(unknown))}.")
    duration = timedelta(minutes=job.duration_minutes)
    latest = job.deadline_utc - duration
    if job.max_deferral_minutes is not None:
        latest = min(latest, job.earliest_start_utc + timedelta(minutes=job.max_deferral_minutes))
    step = timedelta(minutes=settings.scheduling_step_minutes)
    offsets = (latest - job.earliest_start_utc) // step
    candidates = []
    for region in sorted(job.allowed_regions):
        metadata, price = settings.regions[region], settings.prices[region]
        if job.data_residency and metadata.residency != job.data_residency:
            continue
        cost = price.hourly_usd[job.workload_type] * job.duration_minutes / 60 + price.overhead_usd
        if job.max_cost_usd is not None and cost > job.max_cost_usd + 1e-10:
            continue
        for index in range(offsets + 1):
            start = job.earliest_start_utc + index * step
            end = start + duration
            emissions = integrate(grid.get(metadata.zone, {}), start, end, job.power_kw)
            if emissions is not None:
                delay = (start - job.earliest_start_utc).total_seconds() / 3600
                candidates.append(Slot(region, start, end, emissions, cost, delay))
    return candidates


def choose(slots: list[Slot], mode: Mode = "carbon") -> Slot | None:
    if not slots:
        return None
    if mode == "carbon":
        return min(slots, key=lambda s: (s.emissions_g, s.cost_usd, s.start_utc, s.region))
    dimensions = [
        [getattr(slot, field) for slot in slots] for field in ("emissions_g", "cost_usd", "delay_hours")
    ]
    bounds = [(min(values), max(values)) for values in dimensions]

    def score(slot: Slot) -> tuple:
        values = (slot.emissions_g, slot.cost_usd, slot.delay_hours)
        normalized = [
            (value - low) / (high - low) if high > low else 0
            for value, (low, high) in zip(values, bounds, strict=True)
        ]
        weighted = sum(weight * value for weight, value in zip((.65, .25, .10), normalized, strict=True))
        return weighted, slot.cost_usd, slot.start_utc, slot.region

    return min(slots, key=score)


def schedule(job: Workload, slots: list[Slot], mode: Mode = "carbon") -> dict[str, Slot | None]:
    preferred = [slot for slot in slots if slot.region == job.default_region]
    immediate = [slot for slot in slots if slot.start_utc == job.earliest_start_utc]
    return {
        "baseline": min(preferred, key=lambda slot: slot.start_utc, default=None),
        "time_only": choose(preferred, mode),
        "region_only": choose(immediate, mode),
        "combined": choose(slots, mode),
    }


def pareto(slots: list[Slot]) -> list[Slot]:
    """Keep strictly improving carbon as cost increases, collapsing equal points."""
    frontier, best = [], float("inf")
    for slot in sorted(slots, key=lambda s: (s.cost_usd, s.emissions_g, s.start_utc, s.region)):
        if slot.emissions_g < best:
            frontier.append(slot)
            best = slot.emissions_g
    return frontier


def reduction_pct(before: float | None, after: float | None) -> float | None:
    if before is None or after is None or before == 0:
        return None
    return 100 * (before - after) / before


def explain(job: Workload, baseline: Slot | None, selected: Slot | None) -> str:
    assumptions = "Estimates use fixed power, forecast grid intensity and illustrative compute prices."
    if selected is None:
        return (
            "No feasible schedule. No covered slot meets this policy and the workload's "
            "timing, region, residency and budget constraints."
        )
    start = selected.start_utc.strftime("%Y-%m-%d %H:%M UTC")
    text = f"Run {job.job_id} in {selected.region} at {start} for {job.duration_minutes} minutes."
    if baseline is None:
        return f"{text} The preferred-region baseline is infeasible. {assumptions}"
    pct = reduction_pct(baseline.emissions_g, selected.emissions_g)
    change = f"{pct:+.1f}% reduction" if pct is not None else "percentage unavailable for a zero baseline"
    return (
        f"{text} Estimated emissions: {selected.emissions_g:.1f} g vs {baseline.emissions_g:.1f} g "
        f"({change}). Estimated cost delta: ${selected.cost_usd - baseline.cost_usd:+.4f}. {assumptions}"
    )


def frame_grid(frame: pd.DataFrame, time_col: str, value_col: str) -> HourGrid:
    grids = {}
    for zone, group in frame.dropna(subset=[value_col]).groupby("zone_id"):
        grids[zone] = dict(zip(group[time_col], group[value_col], strict=True))
    return grids
