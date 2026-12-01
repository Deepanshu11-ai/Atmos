import os
import unittest
from unittest.mock import patch

import pandas as pd
from fastapi.testclient import TestClient

from carbon_forecast.api import app
from carbon_forecast.model import CarbonForecast, monthly_history
from carbon_forecast.training import supervised, synthetic_bills


def bills():
    return pd.DataFrame({"period": [str(period) for period in pd.period_range("2024-01", periods=12, freq="M")],
                         "co2e_kg": [float(n) for n in range(1, 13)]})


class ForecastTest(unittest.TestCase):
    def test_aggregates_multiple_bills_and_forecasts_next_months(self):
        rows = pd.concat([bills(), pd.DataFrame({"period": ["2024-01"], "co2e_kg": [5.0]})], ignore_index=True)
        result = CarbonForecast().predict(None, rows.iloc[::-1], {"horizon": 2})
        self.assertEqual(result.period.tolist(), ["2025-01", "2025-02"])
        self.assertEqual(result.co2e_kg.tolist(), [6.0, 2.0])

    def test_invalid_and_missing_history(self):
        with self.assertRaisesRegex(ValueError, "Missing billing months"):
            monthly_history(bills().drop(index=3))
        with self.assertRaisesRegex(ValueError, "consecutive complete"):
            monthly_history(bills().iloc[:11])
        bad = bills()
        bad.loc[0, "co2e_kg"] = float("inf")
        with self.assertRaisesRegex(ValueError, "finite"):
            monthly_history(bad)

    def test_future_labels_do_not_change_training_features(self):
        original = synthetic_bills()
        train, validation = supervised(original)
        modified = original.copy()
        modified.loc[modified.period >= "2024-05", "co2e_kg"] *= 2
        updated, updated_validation = supervised(modified)
        pd.testing.assert_frame_equal(train, updated)
        self.assertFalse(validation.equals(updated_validation))

    def test_api_authentication_and_versioned_output(self):
        class Predictor:
            def predict(self, rows, params):
                return CarbonForecast().predict(None, rows, params)

        secret = "local-unit-testing-key-value"
        rows = bills().to_dict(orient="records")
        with TestClient(app) as client, patch.dict(os.environ, {"FORECAST_API_KEY": secret}), \
             patch("carbon_forecast.api.get_model", return_value=(Predictor(), "carbon-example", "12", "synthetic_demo")) as model:
            request = {"bills": rows, "horizon": 1}
            self.assertEqual(client.post("/v1/forecast", json=request).status_code, 401)
            headers = {"X-API-Key": secret}
            self.assertEqual(client.post("/v1/forecast", headers=headers, json={**request, "horizon": 7}).status_code, 422)
            self.assertEqual(client.post("/v1/forecast", headers=headers, json={**request, "bills": rows[:-1] + [rows[0]]}).status_code, 422)
            model.assert_not_called()
            response = client.post("/v1/forecast", headers=headers, json=request)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json(), {"model": "carbon-example", "model_version": "12", "trained_on": "synthetic_demo",
                                               "history_through": "2024-12", "forecast": [{"period": "2025-01", "co2e_kg": 1.0}]})
