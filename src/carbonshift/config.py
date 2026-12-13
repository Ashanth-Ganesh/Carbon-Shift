"""Validated file and environment configuration."""
import os
from pathlib import Path
from typing import Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, Field, NonNegativeFloat, PositiveFloat, model_validator


class Region(BaseModel):
    zone: str
    label: str
    residency: str
    assumption: str


class Profile(BaseModel):
    power_kw: PositiveFloat


class Price(BaseModel):
    overhead_usd: NonNegativeFloat
    hourly_usd: dict[str, NonNegativeFloat]


class Settings(BaseModel):
    model_config = {"allow_inf_nan": False}

    provider: Literal["demo", "electricity_maps"] = "demo"
    storage: Literal["filesystem", "blob"] = "filesystem"
    data_root: Path = Path("data")
    report_root: Path = Path("reports")
    demo_file: Path = Path("data/demo/carbon.csv")
    storage_url: str = ""
    workspace_backend: Literal["filesystem", "blob", "disabled"] = "filesystem"
    workspace_url: str = ""
    forecast_hours: int = Field(24, ge=1, le=24)
    scheduling_step_minutes: int = Field(60, ge=1, le=1440)
    seed: int = Field(42, ge=0)
    history_days: int = Field(42, ge=1, le=365)
    max_age_hours: int = Field(6, ge=1)
    provider_requests_per_minute: int = Field(30, ge=1)
    fallback_to_demo: bool = True
    regions: dict[str, Region]
    profiles: dict[str, Profile]
    prices: dict[str, Price]

    @model_validator(mode="after")
    def check_coverage(self):
        if not self.regions or not self.profiles or set(self.regions) != set(self.prices):
            raise ValueError("Configure regions, compute profiles and one price table per region.")
        if any(set(price.hourly_usd) != set(self.profiles) for price in self.prices.values()):
            raise ValueError("Every region price table must cover every compute profile.")
        if self.storage == "blob" and not self.storage_url:
            raise ValueError("Set AZURE_STORAGE_ACCOUNT_URL or use STORAGE_BACKEND=filesystem.")
        if self.workspace_backend == "blob" and not self.workspace_url.startswith("https://"):
            raise ValueError("Set CARBONSHIFT_WORKSPACE_STORAGE_URL to the HTTPS Blob service endpoint.")
        return self


def load_settings(config_root: Path = Path("config"), **overrides) -> Settings:
    """Load project YAML and apply environment and explicit overrides."""
    load_dotenv()
    with (config_root / "app.yaml").open(encoding="utf-8") as file:
        values = yaml.safe_load(file)
    with (config_root / "regions.yaml").open(encoding="utf-8") as file:
        values["regions"] = yaml.safe_load(file)
    with (config_root / "cost_profiles.yaml").open(encoding="utf-8") as file:
        costs = yaml.safe_load(file)
    values.update(profiles=costs["profiles"], prices=costs["regions"])
    if os.getenv("WEBSITE_SITE_NAME"):
        values["workspace_backend"] = "disabled"
    env = {
        "DATA_PROVIDER": "provider", "STORAGE_BACKEND": "storage", "DATA_ROOT": "data_root",
        "REPORT_ROOT": "report_root", "DEMO_FILE": "demo_file", "AZURE_STORAGE_ACCOUNT_URL": "storage_url",
        "CARBON_FORECAST_HOURS": "forecast_hours", "SCHEDULING_STEP_MINUTES": "scheduling_step_minutes",
        "DEFAULT_RANDOM_SEED": "seed", "CARBON_HISTORY_DAYS": "history_days",
        "ELECTRICITY_MAPS_REQUESTS_PER_MINUTE": "provider_requests_per_minute",
        "CARBON_MAX_AGE_HOURS": "max_age_hours", "FALLBACK_TO_DEMO": "fallback_to_demo",
        "CARBONSHIFT_WORKSPACE_BACKEND": "workspace_backend", "CARBONSHIFT_WORKSPACE_STORAGE_URL": "workspace_url",
    }
    values.update({field: os.environ[key] for key, field in env.items() if key in os.environ})
    return Settings.model_validate(values | overrides)
