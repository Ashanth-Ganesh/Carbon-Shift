"""Functions entry points for the shared CarbonShift ETL."""
import json
from pathlib import Path

import azure.functions as func

from carbonshift.config import load_settings
from carbonshift.ingestion import ProviderError
from carbonshift.pipeline import ingest, make_storage

app = func.FunctionApp()
APP_DIR = Path(__file__).resolve().parent
# In the deployment package, code, configuration and synthetic fixtures share this root.
ROOT = APP_DIR if (APP_DIR / "config").exists() else APP_DIR.parent


def run_ingestion() -> dict:
    settings = load_settings(ROOT / "config")
    if not settings.demo_file.is_absolute():
        settings = settings.model_copy(update={"demo_file": ROOT / settings.demo_file})
    return ingest(settings, make_storage(settings))


@app.function_name(name="IngestHourly")
@app.timer_trigger(arg_name="timer", schedule="%CARBONSHIFT_TIMER_SCHEDULE%", use_monitor=True)
def hourly(timer: func.TimerRequest) -> None:
    run_ingestion()


@app.function_name(name="IngestManual")
@app.route(route="ingest", methods=["POST"], auth_level=func.AuthLevel.FUNCTION)
def manual(req: func.HttpRequest) -> func.HttpResponse:
    try:
        outcome = run_ingestion()
    except ProviderError as error:
        return func.HttpResponse(json.dumps({"error": str(error)}), status_code=503, mimetype="application/json")
    return func.HttpResponse(json.dumps(outcome), status_code=200, mimetype="application/json")
