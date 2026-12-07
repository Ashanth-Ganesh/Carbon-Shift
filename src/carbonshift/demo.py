"""Reproducible synthetic hourly profiles and forecast fixture."""
import csv
import math
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

DEMO_START = datetime(2025, 1, 6, tzinfo=UTC)
ZONE_PROFILES = {
    "US-CAL-CISO": (275, 94, 20),
    "US-TEX-ERCO": (322, 75, 15),
    "US-MIDA-PJM": (359, 57, 7),
}


def generate_demo(path: Path, days: int = 56, seed: int = 42) -> None:
    """Write a deterministic data file with daily, weekly and synoptic variation."""
    rng = random.Random(seed)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["zone_id", "observed_at_utc", "intensity_gco2e_kwh"])
        for zone, (level, swing, trough) in ZONE_PROFILES.items():
            weather = 0.0
            for index in range(days * 24):
                stamp = DEMO_START + timedelta(hours=index)
                weather = 0.91 * weather + rng.gauss(0, 7)
                daily = -swing * math.cos(math.tau * (stamp.hour - trough) / 24)
                weekly = 18 * math.sin(math.tau * (index / 168 + trough / 24))
                slow = 22 * math.sin(math.tau * index / (24 * 31))
                intensity = max(15, level + daily + weekly + slow + weather + rng.gauss(0, 5))
                writer.writerow([zone, stamp.isoformat(), f"{intensity:.2f}"])
