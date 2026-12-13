"""Leakage-controlled recursive forecasting and chronological evaluation."""
import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, root_mean_squared_error
from sklearn.pipeline import make_pipeline
from xgboost import XGBRegressor

from carbonshift.config import Settings
from carbonshift.pipeline import read_observations
from carbonshift.storage import Storage, json_bytes

LAGS = (1, 3, 6, 24)
FEATURES = [
    "hour_sin", "hour_cos", "day_of_week", "month",
    *[f"lag_{offset}" for offset in LAGS], "mean_6", "mean_24", "std_24",
]
METHODS = ("persistence", "seasonal", "xgboost")
COMPARISON_MODELS = ("linear_regression", "random_forest", "xgboost")
MIN_HOURS = 14 * 24
HOUR = pd.Timedelta(hours=1)


def features(history: pd.Series) -> pd.DataFrame:
    """Target-hour calendar features and strictly earlier grid values."""
    stamp = history.index
    angle = 2 * np.pi * stamp.hour / 24
    values = pd.DataFrame({
        "hour_sin": np.sin(angle), "hour_cos": np.cos(angle),
        "day_of_week": stamp.dayofweek, "month": stamp.month,
        **{f"lag_{offset}": history.shift(offset) for offset in LAGS},
        "mean_6": history.shift().rolling(6, min_periods=3).mean(),
        "mean_24": history.shift().rolling(24, min_periods=12).mean(),
        "std_24": history.shift().rolling(24, min_periods=12).std(ddof=0),
    }, index=stamp)
    return values[FEATURES]


def forecast(
    history: pd.Series, origin: pd.Timestamp, horizon: int, model=None, *, prediction_column: str = "xgboost",
) -> pd.DataFrame:
    """Predict from one issue time with no actual data at or after that time."""
    known = history.loc[history.index < origin].dropna()
    if known.empty:
        raise ValueError("Forecast requires at least one past observation.")
    stamps = pd.date_range(origin, periods=horizon, freq="h")
    persistence = float(known.iloc[-1])
    seasonal = known.reindex(stamps - 24 * HOUR).fillna(persistence).to_numpy()
    result = pd.DataFrame({"persistence": persistence, "seasonal": seasonal}, index=stamps)
    if model is not None:
        series = known.reindex(pd.date_range(
            origin - 24 * HOUR, stamps[-1], freq="h",
        ))
        for stamp in stamps:
            row = features(series.loc[:stamp]).iloc[[-1]]
            series.loc[stamp] = max(0.0, float(model.predict(row)[0]))
        result[prediction_column] = series.loc[stamps]
    result.index.name = "forecast_for_utc"
    return result


def time_splits(history: pd.Series) -> tuple[int, int]:
    return int(len(history) * 0.7), int(len(history) * 0.85)


def fit(history: pd.Series, depth: int, seed: int) -> XGBRegressor:
    model = XGBRegressor(
        objective="reg:squarederror", tree_method="hist", device="cpu", n_jobs=2,
        random_state=seed, max_depth=depth, learning_rate=0.06, n_estimators=110,
    )
    labels = history.dropna()
    return model.fit(features(history).loc[labels.index], labels)


def backtest(
    history: pd.Series, start: int, end: int, model=None, *, prediction_column: str = "xgboost",
) -> pd.DataFrame:
    """Issue a 24-hour forecast at each daily origin and join actuals afterward."""
    windows = []
    for offset in range(start, end - 23, 24):
        origin = history.index[offset]
        past = history.iloc[:offset]
        if pd.isna(past.iloc[-1]):
            continue
        predictions = forecast(past, origin, 24, model, prediction_column=prediction_column)
        predictions["actual"] = history.reindex(predictions.index)
        predictions["issued_at_utc"] = origin
        windows.append(predictions.reset_index())
    if not windows:
        return pd.DataFrame(columns=[
            "forecast_for_utc", "actual", "issued_at_utc", "persistence", "seasonal", prediction_column,
        ])
    return pd.concat(windows, ignore_index=True)


def metrics_for(predictions: pd.DataFrame, methods=METHODS) -> pd.DataFrame:
    """Compare methods on identical zone and target rows."""
    rows = []
    if not predictions.empty:
        for scope, frame in [*predictions.groupby("zone_id"), ("pooled", predictions)]:
            samples = frame.dropna(subset=["actual", *methods])
            if samples.empty:
                continue
            for model in methods:
                rows.append({
                    "zone_id": scope, "model": model, "samples": len(samples),
                    "mae": mean_absolute_error(samples.actual, samples[model]),
                    "rmse": root_mean_squared_error(samples.actual, samples[model]),
                })
    return pd.DataFrame(rows, columns=["zone_id", "model", "samples", "mae", "rmse"])


def compare_zone(history: pd.Series, validation_end: int, boosted: pd.DataFrame, seed: int) -> pd.DataFrame:
    """Use the same feature windows, forecast origins and targets for all three regressors."""
    timestamps = ["issued_at_utc", "forecast_for_utc"]
    comparison = boosted[timestamps + ["actual", "zone_id", "xgboost"]].copy()
    training = history.iloc[:validation_end]
    labels = training.dropna()
    inputs = features(training).loc[labels.index]
    alternatives = {
        "linear_regression": LinearRegression(),
        "random_forest": RandomForestRegressor(
            n_estimators=100, max_depth=8, min_samples_leaf=3, n_jobs=1, random_state=seed,
        ),
    }
    for name, regressor in alternatives.items():
        model = make_pipeline(SimpleImputer(strategy="median", add_indicator=True), regressor)
        model.fit(inputs, labels)
        forecast_rows = backtest(history, validation_end, len(history), model, prediction_column=name)
        comparison = comparison.merge(forecast_rows[timestamps + [name]], on=timestamps, validate="one_to_one")
    return comparison


def report_directory(settings: Settings, provider: str) -> Path:
    return settings.report_root / ("demo" if provider == "demo" else "live")


def train(settings: Settings, storage: Storage) -> Path:
    """Train per-zone models, save holdout metrics, then refit for the next forecast."""
    manifest, observations = read_observations(storage)
    provider = manifest["provider"]
    report = report_directory(settings, provider)
    report.mkdir(parents=True, exist_ok=True)
    (report / "models").mkdir(exist_ok=True)
    observations[["zone_id", "observed_at_utc", "intensity_gco2e_kwh", "provider"]].to_csv(
        report / "history.csv", index=False,
    )
    issue = (
        observations.observed_at_utc.max() + HOUR if provider == "demo"
        else pd.Timestamp(manifest["retrieved_at_utc"]).ceil("h")
    )
    predictions, forecasts, comparisons, metadata = [], [], [], {}
    for zone, frame in observations.groupby("zone_id"):
        history = (
            frame.set_index("observed_at_utc").intensity_gco2e_kwh.sort_index().asfreq("h").astype(float)
        )
        train_end, validation_end = time_splits(history)
        model, depth, test = None, None, pd.DataFrame()
        if history.count() >= MIN_HOURS and len(history.iloc[:train_end].dropna()) >= 7 * 24:
            scores = []
            for candidate in (2, 4):
                provisional = fit(history.iloc[:train_end], candidate, settings.seed)
                validation = backtest(history, train_end, validation_end, provisional).dropna(subset=["actual"])
                if not validation.empty:
                    scores.append((mean_absolute_error(validation.actual, validation.xgboost), candidate))
            if scores:
                _, depth = min(scores)
                held_out = fit(history.iloc[:validation_end], depth, settings.seed)
                test = backtest(history, validation_end, len(history), held_out)
                if not test.dropna(subset=["actual"]).empty:
                    model = fit(history, depth, settings.seed)
        method = "xgboost" if model is not None else "seasonal"
        fingerprint = hashlib.sha256(
            f"v1|{provider}|{zone}|{method}|{settings.seed}|{depth}|".encode()
            + history.to_csv().encode()
        ).hexdigest()[:16]
        version = f"{method}-{fingerprint}"
        if model is not None:
            model_path = report / "models" / f"{version}.json"
            model.save_model(model_path)
            test["zone_id"] = zone
            test["model_version"] = version + "-holdout"
            predictions.append(test)
            comparisons.append(compare_zone(history, validation_end, test, settings.seed))
        metadata[zone] = {
            "model_version": version, "method": method, "feature_order": FEATURES, "max_depth": depth,
            "training_cutoff": history.index[-1].isoformat(),
            "train_end_exclusive": history.index[train_end].isoformat(),
            "validation_end_exclusive": history.index[validation_end].isoformat(),
            "observed_samples": int(history.count()), "seed": settings.seed,
            "preprocessing": "UTC hourly grid; missing actuals kept missing; recursive lag predictions",
            "model_path": f"models/{version}.json" if model is not None else None,
        }
        upcoming = forecast(history, issue, settings.forecast_hours, model)
        forecasts.append(upcoming[[method]].rename(columns={method: "predicted_intensity_gco2e_kwh"}).assign(
            zone_id=zone, issued_at_utc=issue, model_version=version, forecast_source=method, provider=provider,
        ).reset_index())
    metrics, evaluation = save_forecasts(report, predictions, forecasts)
    comparison = pd.concat(comparisons, ignore_index=True) if comparisons else pd.DataFrame()
    metrics_for(comparison, COMPARISON_MODELS).to_csv(report / "model_comparison.csv", index=False)
    (report / "model_metadata.json").write_bytes(json_bytes({
        "provider": provider, "requested_provider": manifest["requested_provider"],
        "warnings": manifest["warnings"], "zones": metadata, "issue": issue.isoformat(),
        "retrieved_at_utc": issue.isoformat() if provider == "demo" else manifest["retrieved_at_utc"],
        "freshness_clock": "synthetic simulation" if provider == "demo" else "ingestion UTC",
        "forecast_hours": settings.forecast_hours, "test_rows_with_actual": int(evaluation.actual.notna().sum()),
        "metric_rows": len(metrics),
    }))
    from carbonshift.reporting import forecast_figure

    forecast_figure(report)
    return report


def save_forecasts(report: Path, predictions: list, forecasts: list) -> tuple[pd.DataFrame, pd.DataFrame]:
    evaluation = pd.concat(predictions, ignore_index=True) if predictions else pd.DataFrame(
        columns=["forecast_for_utc", "actual", "issued_at_utc", *METHODS, "zone_id", "model_version"]
    )
    evaluation.to_csv(report / "forecast_predictions.csv", index=False)
    metrics = metrics_for(evaluation)
    metrics.to_csv(report / "forecast_metrics.csv", index=False)
    pd.concat(forecasts, ignore_index=True).to_csv(report / "forecast.csv", index=False)
    return metrics, evaluation


def report_for_current_source(settings: Settings, storage: Storage) -> Path:
    manifest, _ = read_observations(storage)
    return report_directory(settings, manifest["provider"])
