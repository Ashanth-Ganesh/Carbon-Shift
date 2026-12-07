"""Package the Function with the shared ETL and the bundled demo fixture."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
MODULES = ("__init__", "config", "ingestion", "models", "pipeline", "storage")


def package(out: Path) -> Path:
    """Build a source ZIP rooted at host.json for an Azure remote build."""
    out.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(out, "w", ZIP_DEFLATED) as bundle:
        for name in ("function_app.py", "host.json", "requirements.txt"):
            bundle.write(ROOT / "azure_functions" / name, name)
        for module in MODULES:
            target = f"carbonshift/{module}.py"
            bundle.write(ROOT / "src" / target, target)
        for name in ("app", "regions", "cost_profiles"):
            bundle.write(ROOT / "config" / f"{name}.yaml", f"config/{name}.yaml")
        bundle.write(ROOT / "data/demo/carbon.csv", "data/demo/carbon.csv")
    return out


if __name__ == "__main__":
    print(package(ROOT / "dist/carbonshift-function.zip"))
