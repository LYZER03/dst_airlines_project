"""Scénarios synthétiques, sans accès aux bases."""

from datetime import UTC, datetime, timedelta

import pytest

from pipelines.batch.gold.features import MODEL_COLUMNS, build_features

START = datetime(2026, 12, 21, 8, tzinfo=UTC)


def flight(uid, minute, delay=0, **changes):
    planned = START + timedelta(minutes=minute)
    actual = planned + timedelta(minutes=delay)
    return {
        "bronze_id": uid,
        "direction": "arrival",
        "departure_airport": "FIH",
        "arrival_airport": "CDG",
        "scheduled_utc": planned,
        "actual_utc": actual,
        "silver_processed_at": actual + timedelta(minutes=1),
        "delay_minutes": delay,
        "is_eligible": True,
        **changes,
    }


def test_history_and_threshold():
    rows = [flight("a", 0, 15), flight("b", 60, 16), flight("c", 180, -1)]
    features = build_features(reversed(rows), horizon_minutes=60)
    assert features == build_features(rows, horizon_minutes=60)
    assert features["a"]["is_delayed"] == 0
    assert features["b"]["is_delayed"] == 1
    assert features["b"]["prior_route_flights"] == 0
    assert features["c"]["prior_route_flights"] == 2
    assert features["c"]["prior_route_avg_delay_minutes"] == 15.5
    assert features["c"]["prior_route_delay_rate"] == 0.5
    assert features["c"]["decision_utc"] == START + timedelta(hours=2)


def test_late_processing_and_exact_boundary():
    rows = [
        flight("late", 0, silver_processed_at=START + timedelta(days=1)),
        flight("boundary", 5, silver_processed_at=START + timedelta(hours=1)),
        flight("ongoing", 10, 90),
        flight("current", 120),
    ]
    row = build_features(rows, horizon_minutes=60)["current"]
    assert row["prior_route_flights"] == 0
    assert row["prior_route_avg_delay_minutes"] is None
    assert row["prior_route_delay_rate"] is None


def test_frozen_history():
    rows = [flight("a", 0, 30), flight("b", 60), flight("c", 180)]
    result = build_features(
        rows, horizon_minutes=30, history_cutoff_utc=START + timedelta(minutes=45)
    )
    assert result["c"]["prior_route_flights"] == 1
    assert result["c"]["prior_route_avg_delay_minutes"] == 30


def test_no_self_link_or_unknown_route_pooling():
    rows = [
        flight("other", 0, departure_airport="MAD"),
        flight("cancelled", 1, is_eligible=False, actual_utc=None, delay_minutes=None),
        flight("unknown", 2, departure_airport=None),
        flight("early", 60, -10),
    ]
    result = build_features(rows, horizon_minutes=0)
    assert "cancelled" not in result
    assert result["unknown"]["prior_route_flights"] is None
    assert result["early"]["prior_route_flights"] == 0


def test_target_is_separate_from_predictors():
    current = flight("a", 0, 83, weather={"temperature_2m": 10}, opensky={"icao24": "abcdef"})
    row = build_features([current], horizon_minutes=60)["a"]
    assert row["is_delayed"] == 1
    forbidden = {"actual_utc", "delay_minutes", "weather", "opensky", "runway_utc", "bronze_id"}
    assert forbidden.isdisjoint(row)
    assert (forbidden | {"is_delayed", "movement_id"}).isdisjoint(MODEL_COLUMNS)


@pytest.mark.parametrize("horizon", [-1, True, 0.5, None])
def test_bad_horizon(horizon):
    with pytest.raises(ValueError):
        build_features([], horizon_minutes=horizon)


def test_duplicate_ids():
    with pytest.raises(ValueError):
        build_features([flight("a", 0), flight("a", 1)], horizon_minutes=30)
