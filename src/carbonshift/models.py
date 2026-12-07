"""Typed UTC observations and workload constraints."""
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, FiniteFloat, model_validator


def utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


def hour_floor(stamp: datetime) -> datetime:
    return utc(stamp).replace(minute=0, second=0, microsecond=0)


Timestamp = Annotated[AwareDatetime, AfterValidator(utc)]
Nonnegative = Annotated[FiniteFloat, Field(ge=0)]


class Observation(BaseModel):
    zone_id: str = Field(min_length=1)
    observed_at_utc: Timestamp
    intensity_gco2e_kwh: Nonnegative
    provider: Literal["demo", "electricity_maps"]
    signal_type: Literal["average_consumption_lifecycle"] = "average_consumption_lifecycle"
    record_type: Literal["actual"] = "actual"
    retrieved_at_utc: Timestamp
    is_estimated: bool | None = None

    @model_validator(mode="after")
    def check_hour(self):
        dt = self.observed_at_utc
        if dt.minute or dt.second or dt.microsecond:
            raise ValueError("Observations must align to UTC hour boundaries.")
        if dt > self.retrieved_at_utc:
            raise ValueError("An observation cannot be retrieved before its timestamp.")
        return self


class Workload(BaseModel):
    job_id: str = Field(min_length=1)
    workload_type: str
    earliest_start_utc: Timestamp
    deadline_utc: Timestamp
    duration_minutes: int = Field(gt=0)
    allowed_regions: frozenset[str] = Field(min_length=1)
    default_region: str
    power_kw: Annotated[FiniteFloat, Field(gt=0)]
    max_cost_usd: Nonnegative | None = None
    data_residency: str | None = None
    max_deferral_minutes: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def check_window(self):
        if self.earliest_start_utc + timedelta(minutes=self.duration_minutes) > self.deadline_utc:
            raise ValueError("Workload duration must fit within its execution window.")
        if self.default_region not in self.allowed_regions:
            raise ValueError("The preferred region must be in the allowlist.")
        return self
