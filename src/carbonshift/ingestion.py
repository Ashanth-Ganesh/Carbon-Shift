"""Electricity Maps v5 and local CSV provider adapters."""
import csv
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from time import monotonic, sleep
from typing import Protocol

import requests


class ProviderError(RuntimeError):
    """Provider data could not be retrieved or recognized."""


class CarbonDataProvider(Protocol):
    name: str

    def get_history(self, zone: str, start: datetime, end: datetime) -> Iterator[dict]: ...
    def get_latest(self, zone: str) -> dict: ...
    def get_forecast(self, zone: str, horizon_hours: int) -> dict: ...


class LocalCSVProvider:
    """Read synthetic observations in project CSV format."""

    name = "demo"

    def __init__(self, file: Path):
        with file.open(newline="", encoding="utf-8-sig") as stream:
            self.rows = list(csv.DictReader(stream))

    def full_history(self, zone: str) -> dict:
        rows = [row for row in self.rows if row.get("zone_id") == zone]
        return {"zone": zone, "data": [
            {"datetime": row.get("observed_at_utc"), "value": row.get("intensity_gco2e_kwh")}
            for row in rows
        ]}

    def get_history(self, zone: str, start: datetime, end: datetime) -> Iterator[dict]:
        selected = []
        for row in self.full_history(zone)["data"]:
            try:
                stamp = datetime.fromisoformat(row["datetime"])
                if start <= stamp <= end:
                    selected.append(row)
            except (TypeError, ValueError):
                selected.append(row)  # Archive invalid input before normalization discards it.
        yield {"zone": zone, "data": selected}

    def get_latest(self, zone: str) -> dict:
        dated = []
        for row in self.full_history(zone)["data"]:
            try:
                stamp = datetime.fromisoformat(row["datetime"])
                if stamp.tzinfo:
                    dated.append((stamp, row))
            except (TypeError, ValueError):
                continue
        return {"zone": zone, "data": [max(dated, key=lambda item: item[0])[1]] if dated else []}

    def get_forecast(self, zone: str, horizon_hours: int) -> dict:
        raise ProviderError("The demo CSV contains observations. Generate forecasts with the train command.")


class ElectricityMapsProvider:
    """Fetch hourly flow-traced lifecycle carbon intensity."""

    name = "electricity_maps"
    base_url = "https://api.electricitymaps.com/v5/carbon-intensity"

    def __init__(self, key: str, requests_per_minute: int, session: requests.Session | None = None):
        if not key:
            raise ProviderError("Set ELECTRICITY_MAPS_API_KEY or use the demo provider.")
        self.headers = {"auth-token": key}
        self.session = session or requests.Session()
        self.interval = 60 / requests_per_minute
        self.last_request = -self.interval

    def _fetch(self, path: str, zone: str, **query) -> dict:
        params = {
            "zone": zone, "temporalGranularity": "hourly", "resamplingMethod": "NONE",
            "flowTraced": "true", "emissionFactorType": "lifecycle", **query,
        }
        for attempt in range(3):
            sleep(max(0, self.last_request + self.interval - monotonic()))
            self.last_request = monotonic()
            pause = 2 ** attempt
            try:
                response = self.session.get(
                    f"{self.base_url}/{path}", headers=self.headers, params=params, timeout=(5, 15),
                    allow_redirects=False,
                )
            except requests.RequestException:
                failure = "network request failed"
            else:
                status = response.status_code
                if status == 200:
                    try:
                        result = response.json()
                    except ValueError as exc:
                        raise ProviderError("Electricity Maps returned invalid JSON.") from exc
                    if not isinstance(result, dict):
                        raise ProviderError("Electricity Maps returned an unexpected payload.")
                    return result
                failure = f"HTTP {status}"
                if status != 429 and status < 500:
                    raise ProviderError(f"Electricity Maps {failure} for {zone}. Check API access and coverage.")
                retry_after = response.headers.get("Retry-After", "")
                if retry_after.isdecimal():
                    pause = max(pause, int(retry_after))
                elif retry_after:
                    try:
                        retry_time = parsedate_to_datetime(retry_after)
                        pause = max(pause, (retry_time - datetime.now(UTC)).total_seconds())
                    except (TypeError, ValueError):
                        pass
                if pause > 60:
                    raise ProviderError(f"Electricity Maps {failure} for {zone}. Retry later.")
            if attempt < 2:
                sleep(pause)
        raise ProviderError(f"Electricity Maps {failure} for {zone} after three attempts.")

    def get_history(self, zone: str, start: datetime, end: datetime) -> Iterator[dict]:
        hour = timedelta(hours=1)
        while start <= end:
            last = min(end, start + timedelta(days=10) - hour)
            yield self._fetch("actuals/range", zone, start=start.isoformat(), end=last.isoformat())
            start = last + hour

    def get_latest(self, zone: str) -> dict:
        return self._fetch("actuals/latest", zone)

    def get_forecast(self, zone: str, horizon_hours: int) -> dict:
        if not 1 <= horizon_hours <= 72:
            raise ValueError("Electricity Maps forecasts support horizons between 1 and 72 hours.")
        supported = next(hours for hours in (6, 24, 48, 72) if hours >= horizon_hours)
        payload = self._fetch("forecasts/latest", zone, horizonHours=supported)
        if payload.get("zone") != zone or not isinstance(payload.get("data"), list):
            raise ProviderError(f"Unexpected forecast payload for {zone}.")
        return {**payload, "data": payload["data"][:horizon_hours]}
