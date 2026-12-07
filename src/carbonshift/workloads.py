"""Seeded workloads and import of user-provided job CSV files."""
import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

from carbonshift.config import Settings
from carbonshift.models import Workload


def simulate(settings: Settings, origin: datetime, count: int, seed: int) -> list[Workload]:
    """Create flexible jobs with a range of power draws, restrictions and budgets."""
    rng = random.Random(seed)
    regions = sorted(settings.regions)
    profiles = sorted(settings.profiles)
    jobs = []
    for index in range(count):
        preferred = rng.choice(regions)
        profile = rng.choice(profiles)
        allowed = [preferred] + [region for region in regions if region != preferred and rng.random() < 0.78]
        duration = rng.choice([30, 60, 90, 120, 150, 240])
        earliest = origin + timedelta(minutes=rng.randrange(0, 16 * 4) * 15)
        slack = rng.choice([0, 90, 180, 360, 480])
        deadline = min(origin + timedelta(hours=24), earliest + timedelta(minutes=duration + slack))
        rate = settings.prices[preferred]
        baseline_cost = rate.hourly_usd[profile] * duration / 60 + rate.overhead_usd
        jobs.append(Workload(
            job_id=f"job-{index + 1:03d}", workload_type=profile, earliest_start_utc=earliest,
            deadline_utc=deadline, duration_minutes=duration, allowed_regions=allowed,
            default_region=preferred, power_kw=settings.profiles[profile].power_kw,
            max_cost_usd=round(baseline_cost * rng.choice([0.98, 1.015, 1.10, 1.25]), 6),
            data_residency=settings.regions[preferred].residency if index % 2 else None,
            max_deferral_minutes=rng.choice([120, 240, 360]) if index % 4 == 0 else None,
        ))
    return jobs


def read_jobs(path: Path, scenario: str | None = None) -> list[Workload]:
    """Read typed jobs, with allowlists delimited by a vertical bar."""
    with path.open(newline="", encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    jobs = []
    for row in rows:
        if scenario is not None and row.get("scenario") != scenario:
            continue
        row = {key: value for key, value in row.items() if value not in ("", None)}
        row["allowed_regions"] = row.get("allowed_regions", "").split("|")
        jobs.append(Workload.model_validate(row))
    if not jobs or len({job.job_id for job in jobs}) != len(jobs):
        raise ValueError("Job CSV must contain at least one job and unique job IDs.")
    return jobs
