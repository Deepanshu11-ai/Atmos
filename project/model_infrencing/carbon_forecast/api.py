"""Authenticated, stateless forecast API, independent of the Atmos application."""

import hmac
import logging
import os
from functools import lru_cache
from typing import Annotated

import mlflow
import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Security
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, ConfigDict, Field

from carbon_forecast.model import MAX_HORIZON, MAX_KG, MIN_HISTORY, monthly_history

log = logging.getLogger(__name__)
app = FastAPI(title="Bill Carbon Forecast API", version="1.0.0")
api_key = APIKeyHeader(name="X-API-Key", auto_error=False)


class BillRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period: str = Field(pattern=r"^[1-9][0-9]{3}-(0[1-9]|1[0-2])$")
    co2e_kg: float = Field(strict=True, ge=0, le=MAX_KG, allow_inf_nan=False)


class ForecastRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bills: list[BillRow] = Field(min_length=MIN_HISTORY, max_length=1200)
    horizon: int = Field(default=3, strict=True, ge=1, le=MAX_HORIZON)


class ForecastResponse(BaseModel):
    model: str
    model_version: str
    trained_on: str
    history_through: str
    forecast: list[BillRow]


def configured_key() -> str:
    key = os.getenv("FORECAST_API_KEY", "")
    if len(key) < 24:
        raise HTTPException(503, "Forecast API authentication is not configured")
    return key


def require_key(key: Annotated[str | None, Security(api_key)]) -> None:
    if key is None or not hmac.compare_digest(key.encode(), configured_key().encode()):
        raise HTTPException(401, "A valid X-API-Key is required")


@lru_cache(maxsize=1)
def load_champion():
    name = os.getenv("FORECAST_MODEL_NAME", "atmos-carbon-demo")
    tracking = os.getenv("MLFLOW_TRACKING_URI")
    if not tracking:
        raise RuntimeError("MLFLOW_TRACKING_URI is required")
    mlflow.set_tracking_uri(tracking)
    version = mlflow.MlflowClient().get_model_version_by_alias(name, "champion")
    source = version.tags.get("data_source", "unknown")
    if name != "atmos-carbon-demo" and source != "customer_provided":
        raise RuntimeError("Non-demo models must be registered with customer-provided data")
    return mlflow.pyfunc.load_model(f"models:/{name}/{version.version}"), name, str(version.version), source


def get_model():
    try:
        return load_champion()
    except Exception:
        log.exception("Unable to load the MLflow champion")
        raise HTTPException(503, "Forecast model unavailable") from None


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/ready")
def readiness() -> dict:
    configured_key()
    get_model()
    return {"status": "ready"}


@app.post("/v1/forecast", response_model=ForecastResponse, dependencies=[Depends(require_key)])
def forecast(payload: ForecastRequest) -> ForecastResponse:
    rows = pd.DataFrame([bill.model_dump() for bill in payload.bills])
    try:
        history = monthly_history(rows)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    model, name, version, source = get_model()
    try:
        predictions = model.predict(rows, params={"horizon": payload.horizon})
        return ForecastResponse(model=name, model_version=version, trained_on=source,
                                history_through=str(history.index[-1]), forecast=predictions.to_dict(orient="records"))
    except Exception as exc:
        # Do not log exception messages, which may contain request data.
        log.error("Model %s v%s prediction failed (%s)", name, version, type(exc).__name__)
        raise HTTPException(500, "Forecast failed") from None
