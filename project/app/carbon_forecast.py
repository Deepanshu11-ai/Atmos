"""Private connection from Atmos to the standalone MLflow forecast service."""

import json
import os
from datetime import datetime, timezone
from typing import Annotated
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import EmissionAnalysis

MIN_MONTHS = 12
Period = Annotated[str, Field(pattern=r"^[1-9][0-9]{3}-(0[1-9]|1[0-2])$")]


class MonthlyEstimate(BaseModel):
    period: Period
    co2e_kg: float = Field(ge=0, le=1e12, allow_inf_nan=False)


class ServiceForecast(BaseModel):
    model: str = Field(min_length=1, max_length=160)
    model_version: str = Field(min_length=1, max_length=40)
    trained_on: str = Field(min_length=1, max_length=40)
    history_through: Period
    forecast: list[MonthlyEstimate] = Field(min_length=1, max_length=6)


def shift_month(period: str, offset: int) -> str:
    year, month = map(int, period.split("-"))
    year, month = divmod(year * 12 + month - 1 + offset, 12)
    return f"{year:04d}-{month + 1:02d}"


def recent_history(db: Session, department_id: int, current_month: str) -> list[MonthlyEstimate]:
    rows = dict(db.execute(select(EmissionAnalysis.billing_period, func.sum(EmissionAnalysis.co2e_kg))
        .where(EmissionAnalysis.department_id == department_id, EmissionAnalysis.billing_period < current_month)
        .group_by(EmissionAnalysis.billing_period).order_by(EmissionAnalysis.billing_period.desc()).limit(MIN_MONTHS)).all())
    if not rows:
        return []
    history = []
    latest = max(rows)
    for index in range(MIN_MONTHS):
        period = shift_month(latest, -index)
        if period not in rows:
            break
        history.append(MonthlyEstimate(period=period, co2e_kg=rows[period]))
    return history[::-1]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # Never forward the service key to a redirected destination.


def request_estimate(url: str, key: str, history: list[MonthlyEstimate], horizon: int) -> ServiceForecast:
    parsed = urlsplit(url)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None
            or parsed.query or parsed.fragment):
        raise ValueError("Invalid forecast service URL")
    payload = {"bills": [row.model_dump() for row in history], "horizon": horizon}
    request = Request(f"{url.rstrip('/')}/v1/forecast", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json", "X-API-Key": key}, method="POST")
    with build_opener(NoRedirect()).open(request, timeout=8) as response:
        result = ServiceForecast.model_validate_json(response.read(32_769))
    latest = history[-1].period
    expected = [shift_month(latest, i) for i in range(1, horizon + 1)]
    if result.history_through != latest or [point.period for point in result.forecast] != expected:
        raise ValueError("Forecast does not match the requested months")
    return result


def department_forecast(db: Session, department_id: int, horizon: int) -> dict:
    current_month = datetime.now(timezone.utc).strftime("%Y-%m")
    history = recent_history(db, department_id, current_month)
    page = {"history": [row.model_dump() for row in history], "min_months": MIN_MONTHS,
            "stale": bool(history and history[-1].period != shift_month(current_month, -1))}
    if len(history) < MIN_MONTHS:
        return {**page, "status": "insufficient_history"}
    url, key = os.getenv("CARBON_FORECAST_URL"), os.getenv("CARBON_FORECAST_API_KEY")
    if not url or not key:
        return {**page, "status": "not_configured"}
    try:
        result = request_estimate(url, key, history, horizon)
    except (URLError, OSError, ValueError):
        return {**page, "status": "unavailable"}
    return {**page, "status": "ready", **result.model_dump()}
