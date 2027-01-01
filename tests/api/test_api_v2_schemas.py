"""Contrats API V2 sur données synthétiques."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from pipelines.batch.gold.features import MODEL_COLUMNS
from services.backend.v2.schemas import HourlyTraffic, Movement, Overview
from shared.api_v2 import PredictionInput


def request_data():
    return {
        "direction": "arrival",
        "departure_airport": "FIH",
        "arrival_airport": "CDG",
        "scheduled_utc": "2026-07-01T00:15:00+02:00",
        "decision_utc": "2026-06-30T21:15:00Z",
        "prior_route_flights": 0,
        "prior_route_avg_delay_minutes": None,
        "prior_route_delay_rate": None,
    }


def test_gold_contract_midnight():
    row = PredictionInput(**request_data()).model_row()
    assert tuple(row) == MODEL_COLUMNS
    assert row["scheduled_hour_utc"] == 22
    assert row["scheduled_isodow_utc"] == 2
    assert row["scheduled_month_utc"] == 6


@pytest.mark.parametrize(
    "change",
    [
        {"actual_utc": "2026-07-01T00:15:00Z"},
        {"is_delayed": True},
        {"delay_minutes": 20},
        {"decision_utc": "2026-07-01T00:15:00Z"},
        {"scheduled_utc": "2026-07-01T00:15:00"},
        {"direction": "departure"},
        {"arrival_airport": "MAD"},
        {"prior_route_flights": -1},
        {"prior_route_delay_rate": 0.3},
        {"prior_route_flights": 2, "prior_route_avg_delay_minutes": 2, "prior_route_delay_rate": 2},
    ],
)
def test_invalid_prediction(change):
    with pytest.raises(ValidationError):
        PredictionInput(**{**request_data(), **change})


def test_departure_with_history():
    data = request_data()
    data.update(
        direction="departure",
        departure_airport="CDG",
        arrival_airport="MAD",
        prior_route_flights=4,
        prior_route_avg_delay_minutes=-2.5,
        prior_route_delay_rate=0.25,
    )
    assert PredictionInput(**data).model_row()["prior_route_delay_rate"] == 0.25


def test_delay_and_cancellation():
    record = dict(
        movement_id=1,
        target_date="2026-12-21",
        direction="arrival",
        flight_id="test",
        airline="AF",
        flight_number="756",
        departure_airport="FIH",
        arrival_airport="CDG",
        aircraft_type=None,
        scheduled_utc="2026-12-21T06:10:00Z",
        actual_utc="2026-12-21T06:25:00Z",
        delay_minutes=15,
        is_delayed=0,
        is_eligible=True,
        exclusion_reason=None,
    )
    assert Movement(**record).is_delayed is False
    record.update(is_eligible=False, exclusion_reason="cancelled")
    with pytest.raises(ValidationError):
        Movement(**record)
    record.update(delay_minutes=None, is_delayed=None, actual_utc=None)
    assert Movement(**record).delay_minutes is None


def test_rate_uses_only_eligible_movements():
    data = dict(
        total_movements=5,
        cancelled_movements=1,
        eligible_movements=3,
        delayed_movements=1,
        delay_rate=Decimal("0.3333333"),
        avg_delay_minutes=2,
    )
    assert Overview(**data).delay_rate == pytest.approx(1 / 3)
    with pytest.raises(ValidationError):
        Overview(**{**data, "delay_rate": 0.2})


def test_undefined_rate():
    data = dict(
        total_movements=1,
        cancelled_movements=1,
        eligible_movements=0,
        delayed_movements=0,
        delay_rate=None,
        avg_delay_minutes=None,
    )
    assert Overview(**data).delay_rate is None
    with pytest.raises(ValidationError):
        Overview(**{**data, "delay_rate": 0})


def test_traffic_requires_whole_hour():
    with pytest.raises(ValidationError):
        HourlyTraffic(
            scheduled_hour_utc="2026-07-01T02:05:00Z",
            direction="departure",
            scheduled_movements=3,
        )
