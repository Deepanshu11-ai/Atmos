"""Shared feature extraction and the MLflow inference contract."""

import re

import mlflow.pyfunc
import numpy as np
import pandas as pd

MIN_HISTORY = 12
MAX_HORIZON = 6
MAX_KG = 1e12
FEATURES = ["lag_1", "lag_2", "lag_3", "lag_6", "lag_12", "recent_3", "recent_6",
            "seasonal", "month_sin", "month_cos", "horizon"]


def monthly_history(rows: pd.DataFrame) -> pd.Series:
    """Sum analyzed bill rows by service month; don't impute missing bills as zero."""
    if rows.empty:
        raise ValueError("No bill history supplied")
    dates = rows["period"].tolist()
    if any(not isinstance(date, str) or not re.fullmatch(r"[1-9][0-9]{3}-(0[1-9]|1[0-2])", date) for date in dates):
        raise ValueError("Each billing period must use YYYY-MM")
    amounts = pd.to_numeric(rows["co2e_kg"], errors="coerce").to_numpy(dtype=float)
    if not np.isfinite(amounts).all() or (amounts < 0).any() or (amounts > MAX_KG).any():
        raise ValueError("Bill emissions must be finite, non-negative kg CO2e values")
    periods = pd.PeriodIndex(dates, freq="M")
    monthly = pd.Series(amounts, index=periods).groupby(level=0).sum().sort_index()
    if (monthly > MAX_KG).any():
        raise ValueError("Monthly emissions exceed the supported range")
    if not monthly.index.equals(pd.period_range(monthly.index[0], monthly.index[-1], freq="M")):
        raise ValueError("Missing billing months; provide consecutive complete months, with explicit zeroes when verified")
    if len(monthly) < MIN_HISTORY:
        raise ValueError(f"At least {MIN_HISTORY} consecutive complete billing months are required")
    return monthly


def feature_row(history: pd.Series, horizon: int) -> tuple[list[float], float]:
    values = history.to_numpy(dtype=float)[-MIN_HISTORY:]
    scale = max(float(values.mean()), 1.0)
    angle = 2 * np.pi * (history.index[-1] + horizon).month / 12
    row = [*(values[-lag] / scale for lag in (1, 2, 3, 6, 12)), values[-3:].mean() / scale,
           values[-6:].mean() / scale, values[horizon - 13] / scale, np.sin(angle), np.cos(angle), horizon]
    return row, scale


class CarbonForecast(mlflow.pyfunc.PythonModel):
    """Return a direct (not recursive) forecast for one bill history."""

    def __init__(self, estimator=None):
        self.estimator = estimator  # None represents the seasonal-naive baseline.

    def predict(self, context, model_input, params=None):
        horizon = (params or {}).get("horizon", 3)
        if type(horizon) is not int or not 1 <= horizon <= MAX_HORIZON:
            raise ValueError(f"horizon must be from 1 to {MAX_HORIZON}")
        history = monthly_history(model_input)
        rows, scales = zip(*(feature_row(history, h) for h in range(1, horizon + 1)))
        features = pd.DataFrame(rows, columns=FEATURES)
        predictions = features["seasonal"] if self.estimator is None else self.estimator.predict(features)
        kg = np.clip(np.asarray(predictions) * scales, 0, MAX_KG)
        if (history == 0).all():
            kg[:] = 0
        return pd.DataFrame({"period": [str(history.index[-1] + h) for h in range(1, horizon + 1)], "co2e_kg": kg})
