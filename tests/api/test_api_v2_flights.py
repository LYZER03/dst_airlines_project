"""Contrats HTTP V2 sans connexion à PostgreSQL."""

from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-only" * 5)
    from services.backend import auth, main
    from services.backend.v2 import flights

    session = MagicMock()
    monkeypatch.setattr(flights, "gold_session", session)
    conn = session.return_value.__enter__.return_value
    cursor = conn.cursor.return_value.__enter__.return_value
    with TestClient(main.app) as client:
        yield client, session, cursor, auth.get_current_user


@pytest.fixture
def logged(api, monkeypatch):
    client, session, cursor, dependency = api
    monkeypatch.setitem(client.app.dependency_overrides, dependency, lambda: {"role": "user"})
    return client, session, cursor


def movement():
    return {
        "movement_id": 7,
        "target_date": "2026-12-21",
        "direction": "arrival",
        "flight_id": "example",
        "airline": "AF",
        "flight_number": "756",
        "departure_airport": "FIH",
        "arrival_airport": "CDG",
        "aircraft_type": None,
        "scheduled_utc": "2026-12-21T06:10:00Z",
        "actual_utc": "2026-12-21T07:33:00Z",
        "delay_minutes": 83,
        "is_delayed": 1,
        "is_eligible": True,
        "exclusion_reason": None,
    }


@pytest.mark.parametrize("path", ["/v2/flights", "/v2/flights/7"])
def test_auth_required(api, path):
    client, session, _, _ = api
    assert client.get(path).status_code in (401, 403)
    session.assert_not_called()


def test_filtered_page(logged):
    client, _, cursor = logged
    cursor.fetchone.return_value = {"total": 12}
    cursor.fetchall.return_value = [movement()]
    response = client.get(
        "/v2/flights?direction=arrival&departure_airport=FIH&is_delayed=true&limit=1&offset=2"
    )
    assert response.status_code == 200
    assert response.json()["total"] == 12
    assert response.json()["data"][0]["is_delayed"] is True
    count, page = cursor.execute.call_args_list
    assert count.args[1] == ["arrival", "FIH", 1]
    assert page.args[1] == ["arrival", "FIH", 1, 1, 2]
    assert "FIH" not in page.args[0]
    assert "scheduled_utc ASC NULLS LAST, movement_id ASC" in page.args[0]


def test_empty_page_preserves_total_and_false_filters(logged):
    client, _, cursor = logged
    cursor.fetchone.return_value = {"total": 2}
    cursor.fetchall.return_value = []
    result = client.get("/v2/flights?offset=5&is_eligible=true&is_delayed=false")
    assert result.json() == {"limit": 50, "offset": 5, "total": 2, "data": []}
    assert cursor.execute.call_args.args[1] == [True, 0, 50, 5]


@pytest.mark.parametrize(
    "suffix",
    [
        "/0",
        "?limit=501",
        "?offset=-1",
        "?direction=invalid",
        "?date_from=2025-12-31",
        "?date_from=2026-07-02&date_to=2026-07-01",
        "?departure_airport=LFPG",
    ],
)
def test_invalid_filters_before_sql(logged, suffix):
    client, session, _ = logged
    assert client.get("/v2/flights" + suffix).status_code == 422
    session.assert_not_called()


def test_detail_filters_internal_fields(logged):
    client, _, cursor = logged
    cursor.fetchone.return_value = {
        **movement(),
        "runway_utc": None,
        "scheduled_hour_utc": "2026-12-21T06:00:00Z",
        "weather_status": "partial",
        "weather_missing": ["visibility"],
        "weather": {"bronze_id": "internal", "temperature_2m": 4.5},
        "opensky_match_status": "no_candidate",
        "opensky_import_status": "complete",
        "callsign": None,
        "icao24": None,
    }
    result = client.get("/v2/flights/7")
    assert result.status_code == 200
    weather = result.json()["weather_observation"]["weather"]
    assert weather["temperature_2m"] == 4.5
    assert weather["visibility"] is None
    assert "bronze_id" not in weather
    assert cursor.execute.call_args.args[1] == (7,)


def test_missing_movement(logged):
    client, _, cursor = logged
    cursor.fetchone.return_value = None
    assert client.get("/v2/flights/7").status_code == 404


def test_unavailable_database(logged):
    client, session, _ = logged
    session.side_effect = HTTPException(503, "Indisponible")
    assert client.get("/v2/flights").status_code == 503


def test_count_and_results_share_filters(logged):
    client, session, cursor = logged
    cursor.fetchone.return_value = {"total": 0}
    cursor.fetchall.return_value = []
    response = client.get("/v2/flights?date_from=2026-07-01&is_eligible=false&limit=5")
    assert response.status_code == 200
    session.assert_called_once()
    count, results = cursor.execute.call_args_list
    assert count.args[1][-1] is False
    assert results.args[1] == [*count.args[1], 5, 0]
    assert (
        count.args[0].split("WHERE")[1] == results.args[0].split("WHERE")[1].split(" ORDER BY")[0]
    )
