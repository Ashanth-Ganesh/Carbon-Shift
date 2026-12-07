"""Energy accounting, hard constraints and policy comparability."""
from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from carbonshift.config import load_settings
from carbonshift.experiments import analyze, summarize
from carbonshift.models import Workload
from carbonshift.scheduling import Slot, candidate_slots, choose, integrate, reduction_pct, schedule
from carbonshift.workloads import simulate

START = datetime(2025, 11, 2, 5, 45, tzinfo=UTC)


def workload(**overrides):
    values = {
        "job_id": "job", "workload_type": "batch", "earliest_start_utc": START,
        "deadline_utc": START + timedelta(hours=4), "duration_minutes": 90,
        "allowed_regions": {"eastus", "westus"}, "default_region": "eastus",
        "power_kw": 1, "data_residency": "US",
    }
    return Workload(**(values | overrides))


def test_fractional_segments_across_dst_in_utc():
    first = START.replace(minute=0)
    grid = {first + timedelta(hours=i): rate for i, rate in enumerate([100, 200, 300])}
    assert integrate(grid, START, START + timedelta(minutes=90), 1) == pytest.approx(300)
    assert integrate({first: 150}, first, first + timedelta(hours=1), 2) == 300
    assert integrate({first: 150}, START, START + timedelta(hours=1), 2) is None


def test_constraints_and_optimal_choice():
    settings = load_settings()
    east, west = (settings.regions[x].zone for x in ("eastus", "westus"))
    first = START.replace(minute=0)
    grid = {
        east: {first + timedelta(hours=i): rate for i, rate in enumerate([400, 400, 200, 100, 100])},
        west: {first + timedelta(hours=i): 120 - 20 * i for i in range(5)},
    }
    job = workload(max_deferral_minutes=60, max_cost_usd=.15)
    choices = schedule(job, candidate_slots(job, settings, grid))
    assert choices["baseline"].region == "eastus"
    assert choices["time_only"].start_utc == START + timedelta(hours=1)
    assert choices["region_only"].start_utc == START
    assert choices["combined"].start_utc == START + timedelta(hours=1)
    assert choices["combined"].region == "westus"
    assert choices["combined"].end_utc <= job.deadline_utc
    assert not candidate_slots(workload(data_residency="EU"), settings, grid)
    assert not candidate_slots(workload(max_cost_usd=.01), settings, grid)
    assert not candidate_slots(workload(max_deferral_minutes=0), settings, {})
    assert candidate_slots(workload(deadline_utc=START + timedelta(minutes=90)), settings, grid)
    assert all(slot.start_utc == START for slot in candidate_slots(
        workload(deadline_utc=START + timedelta(minutes=90)), settings, grid
    ))


def test_ties_and_zero_baseline():
    choices = [Slot(region, START, START + timedelta(hours=1), 0, .1, 0) for region in ("b", "a")]
    assert choose(choices).region == choose(choices, "balanced").region == "a"
    assert reduction_pct(0, 0) is None


def test_outcomes_independent_of_actuals_and_infeasible_reporting():
    settings = load_settings()
    first = START.replace(minute=0)
    grids = {
        region.zone: {first + timedelta(hours=i): 200 - 5 * i for i in range(24)}
        for region in settings.regions.values()
    }
    jobs = simulate(settings, first, 120, 42)
    assert jobs == simulate(settings, first, 120, 42)
    forecast, _ = analyze(settings, jobs, pd.Timestamp(first), grids, {}, "demo")
    scored, _ = analyze(settings, jobs, pd.Timestamp(first), grids, {}, "demo", grids)
    columns = forecast.columns.difference(["actual_scored_emissions_g"])
    pd.testing.assert_frame_equal(forecast[columns], scored[columns])
    summary = summarize(scored, "actual_scored_emissions_g")
    assert len(summary) == 4
    assert summary.jobs.eq(120).all()
    assert summary.constraint_violations.sum() == 0
    assert forecast.status.eq("no_feasible_schedule").any()
    assert summary.paired_jobs.min() > 0
