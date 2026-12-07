"""Read saved forecast artifacts without runtime training dependencies."""
import json
from pathlib import Path

import pandas as pd


def load_metadata(report: Path) -> dict:
    return json.loads((report / "model_metadata.json").read_text(encoding="utf-8"))


def load_forecast(report: Path, name: str = "forecast.csv") -> pd.DataFrame:
    frame = pd.read_csv(report / name)
    for column in ("issued_at_utc", "forecast_for_utc"):
        frame[column] = pd.to_datetime(frame[column], utc=True)
    return frame
