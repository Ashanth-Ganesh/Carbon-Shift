"""ETL checks with no external requests."""
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from azure.core.exceptions import ResourceNotFoundError

from carbonshift import ingestion, pipeline
from carbonshift.config import load_settings
from carbonshift.ingestion import ElectricityMapsProvider, ProviderError
from carbonshift.storage import BlobStorage, Conflict, FileStorage

NOW = datetime(2025, 3, 3, 0, tzinfo=UTC)


def test_demo_is_idempotent(tmp_path):
    settings = load_settings(data_root=tmp_path)
    storage = FileStorage(tmp_path)
    pipeline.ingest(settings, storage, now=NOW)
    first, baseline = pipeline.read_observations(storage)
    pipeline.ingest(settings, storage, now=NOW + timedelta(hours=1))
    second, current = pipeline.read_observations(storage)
    assert first["run_id"] != second["run_id"]
    assert len(current) == len(baseline) == 56 * 24 * 3
    assert current.duplicated(pipeline.KEY_COLS).sum() == 0
    assert len(list(tmp_path.glob("raw/v1/demo/*/*/*.json"))) == 6


def test_normalize_rejects_invalid_rows_and_mismatched_semantics():
    valid = {"datetime": "2025-03-02T19:00:00-04:00", "value": 55}
    rows = [valid, {**valid, "value": None}, {**valid, "value": -2}, {"value": 8}, "bad"]
    result = pipeline.normalize({"zone": "ZONE", "data": rows}, "electricity_maps", "ZONE", NOW)
    assert len(result) == 1
    assert result[0].observed_at_utc == NOW - timedelta(hours=1)
    with pytest.raises(ProviderError):
        pipeline.normalize({"zone": "ZONE", "data": rows, "flowTraced": False}, "demo", "ZONE", NOW)


def test_v5_rate_limit_and_bounded_chunks(monkeypatch):
    pauses = []
    monkeypatch.setattr(ingestion, "sleep", pauses.append)
    session = Mock()
    session.get.side_effect = [
        Mock(status_code=429, headers={"Retry-After": "3"}),
        Mock(status_code=200, **{"json.return_value": {"data": []}}),
        Mock(status_code=200, **{"json.return_value": {"data": []}}),
    ]
    adapter = ElectricityMapsProvider("example", 30, session)
    assert len(list(adapter.get_history("ZONE", NOW, NOW + timedelta(days=11)))) == 2
    assert 3 in pauses
    call = session.get.call_args_list[0]
    assert call.args[0].endswith("/v5/carbon-intensity/actuals/range")
    assert call.kwargs["headers"] == {"auth-token": "example"}
    assert call.kwargs["params"]["resamplingMethod"] == "NONE"


def test_stale_partial_and_total_live_fallback(tmp_path, monkeypatch):
    class Provider:
        name = "electricity_maps"
        active = True

        def __init__(self, *args):
            pass

        def get_history(self, zone, start, end):
            fresh = "CISO" in zone and self.active
            stamp = end if fresh else end - timedelta(hours=8)
            yield {"zone": zone, "data": [{"datetime": stamp.isoformat(), "value": 50}]}

    monkeypatch.setattr(pipeline, "ElectricityMapsProvider", Provider)
    settings = load_settings(provider="electricity_maps")
    storage = FileStorage(tmp_path)
    result = pipeline.ingest(settings, storage, now=NOW)
    assert list(result["zones"]) == ["US-CAL-CISO"]
    assert result["provider"] == "electricity_maps"
    Provider.active = False
    result = pipeline.ingest(settings, storage, now=NOW + timedelta(hours=1))
    assert result["provider"] == "demo"
    _, observations = pipeline.read_observations(storage)
    assert set(observations.provider) == {"demo"}
    assert len(list(tmp_path.glob("curated/v1/electricity_maps/*.parquet"))) == 3


def test_blob_uses_compare_and_swap():
    from azure.core import MatchConditions
    from azure.core.exceptions import ResourceModifiedError

    client = Mock()
    blob = client.get_blob_client.return_value
    blob.download_blob.side_effect = ResourceNotFoundError()
    store = BlobStorage("https://example.invalid", client)
    assert store.read("raw/record") == (None, None)
    store.write("raw/record", b"payload", expected="etag")
    blob.upload_blob.assert_called_once_with(
        b"payload", overwrite=True, etag="etag", match_condition=MatchConditions.IfNotModified,
    )
    blob.upload_blob.side_effect = ResourceModifiedError()
    with pytest.raises(Conflict):
        store.write("raw/record", b"payload", expected="etag")
