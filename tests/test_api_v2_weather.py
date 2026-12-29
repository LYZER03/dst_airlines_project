"""Tests HTTP sur données synthétiques, sans accès réseau ni base réelle."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from pipelines.batch.silver.weather import UNITS

START = datetime(2026, 12, 31, tzinfo=UTC)
URL = "/v2/weather?day=2026-12-31"


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-only" * 5)
    from services.backend import auth, main
    from services.backend.v2 import weather

    session = MagicMock()
    monkeypatch.setattr(weather, "gold_session", session)
    cursor = session.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    with TestClient(main.app) as client:
        yield client, session, cursor, auth.get_current_user


@pytest.fixture
def logged(api, monkeypatch):
    client, session, cursor, dependency = api
    monkeypatch.setitem(client.app.dependency_overrides, dependency, lambda: {"role": "user"})
    return client, session, cursor


def observation(hour=0, temperature=0.0):
    return {
        "scheduled_hour_utc": START + timedelta(hours=hour),
        "weather_status": "partial",
        "weather_missing": [name for name in UNITS if name != "temperature_2m"],
        "weather": {"temperature_2m": temperature, "bronze_id": "internal"},
    }


def test_jwt_before_database(api):
    client, session, _, _ = api
    assert client.get(URL).status_code in (401, 403)
    session.assert_not_called()


def test_daily_deduplication_and_nulls(logged):
    client, _, cursor = logged
    cursor.fetchall.return_value = [observation(23, -2.0), observation(), observation()]
    result = client.get(URL)
    assert result.status_code == 200
    assert cursor.execute.call_args.args[1] == (START, START + timedelta(days=1))
    report = result.json()
    assert report["units"] == UNITS
    assert len(report["data"]) == 2
    first = report["data"][0]["weather"]
    assert first["temperature_2m"] == 0
    assert first["visibility"] is None
    assert "bronze_id" not in first


@pytest.mark.parametrize("hour", [0, 23])
def test_hour_boundaries(logged, hour):
    client, _, cursor = logged
    cursor.fetchall.return_value = []
    assert client.get(f"{URL}&hour={hour}").json()["data"] == []
    start = START + timedelta(hours=hour)
    assert cursor.execute.call_args.args[1] == (start, start + timedelta(hours=1))


def test_missing_weather(logged):
    client, _, cursor = logged
    row = observation()
    row.update(weather={}, weather_missing=list(UNITS), weather_status="missing")
    cursor.fetchall.return_value = [row]
    assert client.get(URL).json()["data"][0]["weather_status"] == "missing"


@pytest.mark.parametrize(
    "query", ["", "?day=2025-01-01", "?day=2026-02-30", "?day=2026-06-01&hour=24"]
)
def test_invalid_filter(logged, query):
    client, session, _ = logged
    assert client.get("/v2/weather" + query).status_code == 422
    session.assert_not_called()


def test_conflicting_hour(logged):
    client, _, cursor = logged
    cursor.fetchall.return_value = [observation(), observation(temperature=15)]
    assert client.get(URL).status_code == 503


def test_inconsistent_missing_fields(logged):
    client, _, cursor = logged
    cursor.fetchall.return_value = [dict(observation(), weather_missing=[])]
    assert client.get(URL).status_code == 503


def test_service_unavailable(logged):
    client, session, _ = logged
    session.side_effect = HTTPException(503, "Indisponible")
    assert client.get(URL).status_code == 503
