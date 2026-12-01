# Bill Carbon Forecast API

A standalone service for predicting monthly **kg CO₂e** from analyzed bills. It doesn't require an Atmos account, database, or LLM. Each request supplies one site's or department's billing history; requests aren't saved or used for training. This is an estimate of future **bill-covered emissions**, not a raw PDF parser, certified footprint, or physical emissions measurement.

## Start the demo

From `project/model_infrencing`, with Python 3.12 and Docker Compose:

```sh
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-notebook.txt
cp .env.example .env
python -c 'import secrets; print(secrets.token_urlsafe(32))'
```

Set `FORECAST_API_KEY` in `.env` to the generated value. Start the services and register a demo model:

```sh
docker compose up --build -d
export MLFLOW_TRACKING_URI=http://127.0.0.1:5000
FORECAST_PROMOTE=1 jupyter nbconvert --to notebook --execute train_forecast.ipynb --output train_forecast.executed.ipynb
curl -fsS http://127.0.0.1:8011/ready
```

Open the [MLflow dashboard](http://127.0.0.1:5000) for runs, metrics, and versions, or the [API docs](http://127.0.0.1:8011/docs) to authorize with `X-API-Key` and try a forecast. The demo model reports `trained_on: synthetic_demo`. It is not a model validated for customer use. Docker defaults to host port `8011` so it can run alongside a standalone Uvicorn server on `8010`; set `FORECAST_HOST_PORT` in `.env` to choose a different free port. Docker's registry is separate from the standalone registry: run the notebook against Docker's `MLFLOW_TRACKING_URI` before checking readiness.

**Without Docker:** Run the same notebook without `MLFLOW_TRACKING_URI` to use `mlflow.db` in this directory. Then set `MLFLOW_TRACKING_URI="sqlite:///$PWD/mlflow.db"`, export the API key, and start `python -m uvicorn carbon_forecast.api:app --host 127.0.0.1 --port 8010`. Keep the local registry and its artifact directory together.

## Forecast API

`POST /v1/forecast` takes `bills` (up to 1,200 bill rows) and `horizon` (1–6 months, default 3). Use billing/service month, not invoice upload date. Sum multiple legitimate bills in one month, deduplicate them upstream, and submit at least **12 consecutive, complete months**. Don't submit a partial current month; use explicit zeroes only for verified zero-emission months. Don't include bill PDFs, customer identities, or payment data.

This example creates 12 demo monthly rows. Read `FORECAST_API_KEY` from your secure environment; never embed it in browser code or send it in the URL.

```sh
python -c 'import json; print(json.dumps({"horizon": 3, "bills": [{"period": f"2024-{m:02d}", "co2e_kg": 600 + 10*m} for m in range(1, 13)]}))' \
  | curl -fsS http://127.0.0.1:8011/v1/forecast \
      -H "X-API-Key: $FORECAST_API_KEY" -H 'Content-Type: application/json' --data-binary @-
```

The response contains `model`, `model_version`, `trained_on`, `history_through`, and one `{period, co2e_kg}` entry for each forecast month. Invalid or incomplete input gets `422`; an unavailable model gets `503`. `/health` checks the process; `/ready` checks auth configuration and the model.

Atmos users can adapt the authenticated `GET /api/emissions?department_id=…` response: its `monthly` array already has the fields accepted by `bills`. Verify that all relevant bills are in the month and that the latest month is complete before submitting it. This service does not connect to that endpoint itself.

### Connect the Forecast section in Atmos

With the forecast service running and `/ready` returning `200`, set `CARBON_FORECAST_URL=http://127.0.0.1:8011` (Docker) or `http://127.0.0.1:8010` (standalone Uvicorn), and set `CARBON_FORECAST_API_KEY` to the same value as the service's `FORECAST_API_KEY` in the main `project/.env`. Then restart Atmos. For a containerized or hosted Atmos backend, use an address reachable from that backend. `127.0.0.1` inside a container means that container, not your host. Use a private network or HTTPS for deployed connections.

Workspace admins and compliance managers can open **Forecast** beside **Emissions**. Atmos applies its existing department access rules, sums analyzed bills by closed billing month, and sends only the latest 12 consecutive monthly totals to the service. PDFs are not sent to the model, and the service key stays on the server. Recorded amounts are estimates from bills; months missing records are never assumed to be zero.

## Train and maintain a customer model

1. Prepare a CSV with `series_id,period,co2e_kg`. `series_id` is an anonymized, stable site or department identifier. Use one row per analyzed bill or one row per monthly total, **not both**. Use authorized, representative data with at least 30 recent complete months for training and validation; multiple sites are recommended for a model intended to generalize.
2. Export `FORECAST_BILLS_CSV=/path/to/bills.csv`, `FORECAST_MODEL_NAME=atmos-carbon-forecast`, and `MLFLOW_TRACKING_URI` and run `train_forecast.ipynb`. It compares seasonal-naive, Ridge, and random forest with a chronological validation window. It logs aggregate/per-horizon MAE, normalized MAE, candidate parameters, and a versioned PyFunc artifact. The baseline is allowed to win. The registry example is synthetic, even for a model trained on real data.
3. Evaluate the chosen model with separate customer sites or a later holdout, then set the registry model's **champion** alias to the approved version in MLflow. The notebook sets this alias only with the opt-in `FORECAST_PROMOTE=1`. Set the API's `FORECAST_MODEL_NAME` to that model and restart (or recreate the Compose `forecast` service if `.env` changed). Each API worker pins one model version until restart. Roll back by moving the alias to a prior version and restarting.
4. Retrain as new complete months arrive. Monitor forecast error against actual subsequent bills and revalidate on scope changes. The notebook does not provide calibrated prediction intervals; don't treat the estimates as certainties.

## Before selling hosted access

This is a deployable MVP, not a billing or multi-tenant platform. Use a separate deployment/key per client, or put the API behind a TLS gateway that manages per-customer authentication, rate and body-size limits, usage metering, and billing. Keep the MLflow server private with separate writer/read access; only load trusted model artifacts. For production, use a durable MLflow database and artifact store, align and pin training/serving dependency versions, back them up, and disable request body logging at the gateway. Do not promote the synthetic demo for real-world recommendations.

Run service tests with `python -m unittest discover -s tests` after installing `requirements-notebook.txt`.
