"""Data preparation for the notebook's chronological model comparison."""

import numpy as np
import pandas as pd

from carbon_forecast.model import FEATURES, MAX_HORIZON, MIN_HISTORY, feature_row, monthly_history


def synthetic_bills() -> pd.DataFrame:
    """Deterministic demo only: independent load profiles with yearly seasonality."""
    rng = np.random.default_rng(17)
    months = pd.period_range("2021-01", periods=48, freq="M")
    rows = []
    for customer in range(8):
        base = 200 * (customer + 1)
        for i, month in enumerate(months):
            total = base * (1 + 0.17 * np.sin(2 * np.pi * i / 12) + 0.003 * i + rng.normal(0, 0.035))
            for fraction in (0.65, 0.35):
                rows.append((f"demo-{customer}", str(month), total * fraction))
    return pd.DataFrame(rows, columns=["series_id", "period", "co2e_kg"])


def supervised(rows: pd.DataFrame, validation_months: int = 8) -> tuple[pd.DataFrame, pd.DataFrame]:
    if not {"series_id", "period", "co2e_kg"} <= set(rows) or rows.empty or rows["series_id"].isna().any():
        raise ValueError("Provide nonempty series_id, period, co2e_kg columns")
    histories = [monthly_history(group) for _, group in rows.groupby("series_id", sort=False)]
    cutoff = max(series.index[-1] for series in histories) - validation_months
    train, validation = [], []
    for series in histories:
        for i in range(MIN_HISTORY, len(series)):
            history = series.iloc[:i]
            for h in range(1, min(MAX_HORIZON, len(series) - i) + 1):
                idx = i + h - 1
                features, scale = feature_row(history, h)
                row = [*features, scale, float(series.iloc[idx])]
                # An origin that straddles the cutoff is allowed for validation,
                # but every training label must be on or before the cutoff.
                (train if series.index[idx] <= cutoff else validation).append(row)
    columns = [*FEATURES, "scale", "target_kg"]
    training, holdout = pd.DataFrame(train, columns=columns), pd.DataFrame(validation, columns=columns)
    if len(training) < 24 or not set(range(1, MAX_HORIZON + 1)) <= set(holdout["horizon"]):
        raise ValueError("Not enough history to train and validate all six horizons; supply at least 30 recent complete months")
    return training, holdout
