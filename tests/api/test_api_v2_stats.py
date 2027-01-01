"""Indicateurs V2 sur doublures, sans connexion réelle."""

from datetime import date, datetime, timezone
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-only" * 5)
    from services.backend import auth, main
    from services.backend.v2 import stats

    session = MagicMock()
    monkeypatch.setattr(stats, "gold_session", session)
    cursor = session.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    with TestClient(main.app) as client:
        yield client, session, cursor, auth.get_current_user


@pytest.fixture
def logged(api, monkeypatch):
    client, session, cursor, dependency = api
    monkeypatch.setitem(client.app.dependency_overrides, dependency, lambda: {"role": "user"})
    return client, session, cursor


@pytest.mark.parametrize("route", ["overview", "daily", "routes", "traffic"])
def test_authentication(api, route):
    client, session, _, _ = api
    assert client.get("/v2/stats/" + route).status_code in (401, 403)
    session.assert_not_called()


def test_overview(logged):
    client, _, cursor = logged
    cursor.fetchone.return_value = {
        "total_movements": 7,
        "eligible_movements": 4,
        "cancelled_movements": 1,
        "delayed_movements": 1,
        "delay_rate": 0.25,
        "avg_delay_minutes": -1.5,
    }
    result = client.get("/v2/stats/overview?direction=arrival")
    assert result.status_code == 200
    assert result.json()["delay_rate"] == 0.25
    assert result.json()["avg_delay_minutes"] == -1.5
    sql, params = cursor.execute.call_args.args
    assert "AVG(is_delayed::double precision) FILTER (WHERE is_eligible)" in sql
    assert params == [date(2026, 1, 1), date(2027, 1, 1), "arrival"]


def test_empty_summary(logged):
    client, _, cursor = logged
    cursor.fetchone.return_value = {
        "total_movements": 0,
        "eligible_movements": 0,
        "cancelled_movements": 0,
        "delayed_movements": 0,
        "delay_rate": None,
        "avg_delay_minutes": None,
    }
    assert client.get("/v2/stats/overview").json()["delay_rate"] is None


@pytest.mark.parametrize("route", ["daily", "routes", "traffic"])
def test_paging_and_dates(logged, route):
    client, _, cursor = logged
    cursor.fetchone.return_value = {"total": 2}
    cursor.fetchall.return_value = []
    response = client.get(
        f"/v2/stats/{route}?date_from=2026-07-01&date_to=2026-07-01&limit=1&offset=2"
    )
    assert response.json() == {"limit": 1, "offset": 2, "total": 2, "data": []}
    sql, params = cursor.execute.call_args.args
    assert "ORDER BY" in sql
    assert params[-2:] == [1, 2]
    if route == "traffic":
        assert params[:2] == [datetime(2026, 7, d, tzinfo=timezone.utc) for d in (1, 2)]
    else:
        assert params[:2] == [date(2026, 7, 1), date(2026, 7, 2)]


def test_route_filters(logged):
    client, _, cursor = logged
    cursor.fetchone.return_value = {"total": 0}
    cursor.fetchall.return_value = []
    result = client.get("/v2/stats/routes?departure_airport=FIH&arrival_airport=CDG")
    assert result.status_code == 200
    sql, params = cursor.execute.call_args.args
    assert "FIH" not in sql
    assert params[2:4] == ["FIH", "CDG"]


@pytest.mark.parametrize(
    "suffix",
    [
        "daily?limit=501",
        "routes?departure_airport=LFPG",
        "overview?direction=other",
        "traffic?date_to=2025-01-01",
        "daily?date_from=2026-07-02&date_to=2026-07-01",
    ],
)
def test_invalid_filters(logged, suffix):
    client, session, _ = logged
    assert client.get("/v2/stats/" + suffix).status_code == 422
    session.assert_not_called()


def test_database_unavailable(logged):
    client, session, _ = logged
    session.side_effect = HTTPException(503, "Indisponible")
    assert client.get("/v2/stats/daily").status_code == 503
