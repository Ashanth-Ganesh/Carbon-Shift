"""Build a ZIP containing the public Streamlit demo and its synthetic reports."""
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
MODULES = (
    "__init__", "accounts", "artifacts", "config", "experiments", "models", "scheduling", "storage",
    "uploads", "workloads",
)
REPORTS = (
    "baseline_vs_optimized.png", "cost_carbon_pareto.png", "experiment.json", "forecast.csv",
    "forecast_metrics.csv", "historical_vs_forecast.png", "history.csv", "model_metadata.json",
    "model_comparison.csv", "pareto_candidates.csv", "recommendations.csv", "scenario_summary.csv",
)


def package(out: Path) -> Path:
    """Include just the runtime code, configuration and reviewed demo artifacts."""
    report_root = ROOT / "reports/demo"
    for metadata in ("model_metadata.json", "experiment.json"):
        details = json.loads((report_root / metadata).read_text(encoding="utf-8"))
        if details["provider"] != "demo" or details.get("uses_custom_jobs"):
            raise ValueError("Regenerate the synthetic reports with seeded demo jobs before public deployment.")

    out.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(out, "w", ZIP_DEFLATED) as archive:
        for name in ("dashboard/app.py", "dashboard/workspace.py"):
            archive.write(ROOT / name, name)
        archive.write(ROOT / "dashboard/requirements.txt", "requirements.txt")
        archive.write(ROOT / ".streamlit/config.toml", ".streamlit/config.toml")
        for module in MODULES:
            name = f"carbonshift/{module}.py"
            archive.write(ROOT / "src" / name, name)
        for name in ("app", "regions", "cost_profiles"):
            config = f"config/{name}.yaml"
            archive.write(ROOT / config, config)
        for name in REPORTS:
            archive.write(report_root / name, f"reports/demo/{name}")
    return out


if __name__ == "__main__":
    print(package(ROOT / "dist/carbonshift-dashboard.zip"))
