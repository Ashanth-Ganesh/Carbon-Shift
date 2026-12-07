"""Exercise both ingestion trigger entry points without live Azure."""
import json

import azure.functions as func

from azure_functions import function_app
from azure_functions.function_app import app
from carbonshift.ingestion import ProviderError


def test_registered_triggers_and_http(monkeypatch):
    functions = {function.get_function_name(): function for function in app.get_functions()}
    assert set(functions) == {"IngestHourly", "IngestManual"}
    assert functions["IngestHourly"].get_trigger().get_dict_repr()["schedule"] == "%CARBONSHIFT_TIMER_SCHEDULE%"
    assert functions["IngestManual"].get_trigger().auth_level == func.AuthLevel.FUNCTION
    calls = []

    def run():
        calls.append(True)
        return {"provider": "demo"}

    monkeypatch.setattr(function_app, "run_ingestion", run)
    functions["IngestHourly"].get_user_function()(None)
    result = functions["IngestManual"].get_user_function()(None)
    assert result.status_code == 200
    assert json.loads(result.get_body()) == {"provider": "demo"}
    assert len(calls) == 2

    def fail():
        raise ProviderError("No usable coverage.")

    monkeypatch.setattr(function_app, "run_ingestion", fail)
    assert functions["IngestManual"].get_user_function()(None).status_code == 503
