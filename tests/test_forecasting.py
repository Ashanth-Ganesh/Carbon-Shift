"""Time alignment and leakage checks."""
import numpy as np
import pandas as pd

from carbonshift.forecasting import FEATURES, features, forecast, time_splits


def test_features_use_only_past():
    index = pd.date_range("2025-01-01", periods=100, freq="h", tz="UTC")
    history = pd.Series(np.arange(100, dtype=float), index=index)
    modified = history.copy()
    modified.loc[index[50]:] = 9999
    pd.testing.assert_series_equal(features(history).loc[index[50]], features(modified).loc[index[50]])
    assert features(history).loc[index[50], "lag_1"] == 49
    assert time_splits(history) == (70, 85)


def test_recursive_forecast_is_bounded_and_ignores_future_actuals():
    index = pd.date_range("2025-01-01", periods=100, freq="h", tz="UTC")
    history = pd.Series(np.arange(100, dtype=float), index=index)
    issues = []

    class Dummy:
        def predict(self, row):
            assert list(row.columns) == FEATURES
            issues.append(float(row.lag_1.iloc[0]))
            return [row.lag_1.iloc[0] + 2]

    prediction = forecast(history, index[50], 24, Dummy())
    assert len(prediction) == 24
    assert prediction.index[-1] == index[73]
    assert issues[:3] == [49, 51, 53]
    assert prediction.seasonal.iloc[0] == 26
    assert prediction.persistence.iloc[-1] == 49
