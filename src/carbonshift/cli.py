"""Local CarbonShift commands."""
import argparse
import logging
from pathlib import Path

from carbonshift.config import load_settings
from carbonshift.pipeline import ingest, make_storage


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    ingestion = commands.add_parser("ingest", help="Fetch and persist hourly observations.")
    ingestion.add_argument("--provider", choices=["demo", "electricity_maps"])
    commands.add_parser("train", help="Backtest and train models for the available zones.")
    experiment = commands.add_parser("experiment", help="Generate current and held-out scheduling reports.")
    experiment.add_argument("--seed", type=int)
    experiment.add_argument("--jobs", type=Path, help="Use a workload CSV for current recommendations.")
    experiment.add_argument("--count", type=int, default=120)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = load_settings(**({"provider": args.provider} if getattr(args, "provider", None) else {}))
    storage = make_storage(settings)
    if args.command == "ingest":
        manifest = ingest(settings, storage)
        print(f"Stored {manifest['provider']} observations for {len(manifest['zones'])} zones.")
    elif args.command == "train":
        from carbonshift.forecasting import train

        print(f"Forecast and evaluation saved in {train(settings, storage)}")
    else:
        from carbonshift.experiments import run_experiment
        from carbonshift.forecasting import report_for_current_source
        from carbonshift.workloads import read_jobs

        if args.count < 1:
            parser.error("--count must be positive")
        report = report_for_current_source(settings, storage)
        jobs = read_jobs(args.jobs) if args.jobs else None
        seed = settings.seed if args.seed is None else args.seed
        print(f"Schedule results saved in {run_experiment(settings, report, seed, args.count, jobs)}")


if __name__ == "__main__":
    main()
