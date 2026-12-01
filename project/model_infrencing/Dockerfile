FROM python:3.12-slim

WORKDIR /srv/forecast
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home forecast \
    && mkdir /state && chown forecast:forecast /state
COPY carbon_forecast ./carbon_forecast
USER forecast
EXPOSE 8000
CMD ["uvicorn", "carbon_forecast.api:app", "--host", "0.0.0.0", "--port", "8000"]
