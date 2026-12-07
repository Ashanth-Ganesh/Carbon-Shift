"""Normalize, archive and publish versioned hourly carbon observations."""
import json
import logging
import os
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from io import BytesIO
from uuid import uuid4

import pandas as pd
from pydantic import ValidationError

from carbonshift.config import Settings
from carbonshift.ingestion import ElectricityMapsProvider, LocalCSVProvider, ProviderError
from carbonshift.models import Observation, hour_floor
from carbonshift.storage import BlobStorage, FileStorage, Storage, json_bytes, update

log = logging.getLogger(__name__)
MANIFEST = "curated/v1/latest.json"
KEY_COLS = ["provider", "zone_id", "observed_at_utc", "record_type"]


def make_storage(settings: Settings) -> Storage:
    if settings.storage == "blob":
        return BlobStorage(settings.storage_url)
    return FileStorage(settings.data_root)


def normalize(payload: dict, provider: str, zone: str, retrieved: datetime) -> list[Observation]:
    """Reject wrong-signal payloads and retain only valid hourly actuals."""
    if (
        payload.get("zone") != zone
        or not isinstance(payload.get("data"), list)
        or payload.get("flowTraced", True) is not True
        or payload.get("emissionFactorType", "lifecycle") != "lifecycle"
        or payload.get("temporalGranularity", "hourly") != "hourly"
        or payload.get("unit", "gCO₂eq/kWh") not in {"gCO₂eq/kWh", "gCO2eq/kWh", "gCO2e/kWh"}
    ):
        raise ProviderError(f"Unexpected zone, unit, resolution or signal for {zone}.")
    records = []
    invalid = 0
    for row in payload["data"]:
        if not isinstance(row, dict):
            invalid += 1
            continue
        try:
            records.append(Observation(
                zone_id=zone, observed_at_utc=row.get("datetime"), intensity_gco2e_kwh=row.get("value"),
                provider=provider, retrieved_at_utc=retrieved, is_estimated=row.get("isEstimated"),
            ))
        except ValidationError:
            invalid += 1
    if invalid:
        log.warning("ingest_invalid_rows provider=%s zone=%s count=%d", provider, zone, invalid)
    return records


def merge_records(previous: bytes | None, records: Iterable[Observation]) -> bytes:
    frame = pd.DataFrame([row.model_dump() for row in records])
    if previous is not None:
        frame = pd.concat([pd.read_parquet(BytesIO(previous)), frame], ignore_index=True)
    frame = frame.sort_values("retrieved_at_utc", kind="stable").drop_duplicates(KEY_COLS, keep="last")
    return frame.sort_values(KEY_COLS).to_parquet(index=False)


def ingest(settings: Settings, storage: Storage, *, now: datetime | None = None) -> dict:
    """Ingest an hourly snapshot, falling back to synthetic data if live coverage is unavailable."""
    now = now or datetime.now(UTC)
    run_id = f"{now:%Y%m%dT%H%M%S}-{uuid4().hex[:10]}"
    zones = sorted({region.zone for region in settings.regions.values()})
    end = hour_floor(now) - timedelta(hours=1)
    start = end - timedelta(days=settings.history_days) + timedelta(hours=1)
    warnings: list[str] = []

    def collect(provider) -> dict[str, dict]:
        active = {}
        for zone in zones:
            observations = []
            try:
                history = (provider.full_history(zone),) if isinstance(provider, LocalCSVProvider) else (
                    provider.get_history(zone, start, end)
                )
                for part, payload in enumerate(history):
                    raw_key = f"raw/v1/{provider.name}/{run_id}/{zone}/{part:03d}.json"
                    storage.write(raw_key, json_bytes(payload), expected=None)
                    observations.extend(normalize(payload, provider.name, zone, now))
            except ProviderError as exc:
                warnings.append(str(exc))
            if provider.name != "demo":
                observations = [row for row in observations if start <= row.observed_at_utc <= end]
            if not observations:
                warnings.append(f"No valid {provider.name} observations for {zone}.")
                continue
            key = f"curated/v1/{provider.name}/{zone}.parquet"
            update(storage, key, lambda previous: merge_records(previous, observations))
            latest = max(row.observed_at_utc for row in observations)
            if provider.name != "demo" and now - latest > timedelta(hours=settings.max_age_hours):
                warnings.append(f"Live observations for {zone} are stale ({latest.isoformat()}).")
                continue
            active[zone] = {"path": key, "latest_observation": latest.isoformat()}
        return active

    provider = settings.provider
    active = {}
    if provider == "electricity_maps":
        try:
            live = ElectricityMapsProvider(
                os.getenv("ELECTRICITY_MAPS_API_KEY", ""), settings.provider_requests_per_minute,
            )
            active = collect(live)
        except ProviderError as exc:
            warnings.append(str(exc))
        if not active and settings.fallback_to_demo:
            provider = "demo"
            warnings.append("Live coverage unavailable. Using the synthetic demo dataset.")
    if provider == "demo":
        active = collect(LocalCSVProvider(settings.demo_file))
    for warning in warnings:
        log.warning("ingest_coverage %s", warning)
    if not active:
        raise ProviderError("No zones have usable data. Check API access or run ingest --provider demo.")
    manifest = {
        "schema_version": 1, "run_id": run_id, "requested_provider": settings.provider,
        "provider": provider, "retrieved_at_utc": now.isoformat(), "zones": active, "warnings": warnings,
    }
    update(storage, MANIFEST, lambda previous: (
        previous if previous and json.loads(previous)["retrieved_at_utc"] > now.isoformat()
        else json_bytes(manifest)
    ))
    log.info("ingest_complete run=%s provider=%s zones=%d", run_id, provider, len(active))
    return manifest


def read_observations(storage: Storage) -> tuple[dict, pd.DataFrame]:
    """Read the source and zone set selected by the latest completed ingestion."""
    raw, _ = storage.read(MANIFEST)
    if raw is None:
        raise FileNotFoundError("Run python -m carbonshift.cli ingest before training.")
    manifest = json.loads(raw)
    frames = []
    for entry in manifest["zones"].values():
        payload, _ = storage.read(entry["path"])
        if payload is None:
            raise FileNotFoundError(entry["path"])
        frame = pd.read_parquet(BytesIO(payload))
        frames.append(frame[frame.observed_at_utc <= pd.Timestamp(entry["latest_observation"])])
    return manifest, pd.concat(frames, ignore_index=True)
