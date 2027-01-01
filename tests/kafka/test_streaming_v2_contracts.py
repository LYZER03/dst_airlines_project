import json

import pytest

from pipelines.streaming.v2.contracts import MAX_BYTES, ReplayEvent, decode, encode
from shared.api_v2 import ModelInfo, PredictionInput


@pytest.fixture
def data():
    return {
        "schema_version": "2.0",
        "event_type": "cdg.historical.prediction",
        "movement_id": 42,
        "target_date": "2026-07-01",
        "feature_version": "2026.1-h60-rolling",
        "payload": {
            "direction": "arrival",
            "departure_airport": "FIH",
            "arrival_airport": "CDG",
            "scheduled_utc": "2026-07-01T00:15:00+02:00",
            "decision_utc": "2026-06-30T21:15:00Z",
            "prior_route_flights": 0,
            "prior_route_avg_delay_minutes": None,
            "prior_route_delay_rate": None,
        },
    }


def model(version):
    return ModelInfo(
        classifier="logistic",
        regressor="ridge",
        feature_version=version,
        history_mode="strict",
        horizon_minutes=60,
    )


def test_protocol(data):
    event = ReplayEvent.model_validate(data)
    key, raw = encode(event)
    assert decode(key, raw) == event
    body = event.prediction_body(model(event.feature_version))
    assert set(body) == set(PredictionInput.model_fields)
    assert PredictionInput.model_validate(body).scheduled_utc.hour == 22
    assert event.target_date.day == 1
    data["payload"]["scheduled_utc"] = "2026-06-30T22:15:00Z"
    assert encode(ReplayEvent.model_validate(data)) == (key, raw)
    data["movement_id"] = 43
    assert encode(ReplayEvent.model_validate(data))[0] != key


@pytest.mark.parametrize("field", ["is_delayed", "delay_minutes", "actual_utc", "weather", "jwt"])
def test_extra_fields(data, field):
    for target in (data, data["payload"]):
        target[field] = 1
        with pytest.raises(ValueError):
            ReplayEvent.model_validate(data)
        del target[field]


@pytest.mark.parametrize(
    "version",
    ["2026.1-h30-rolling", "2026.1-h60-rolling-simlag10", "2026.1-h60-2026-06-01T00:00:00"],
)
def test_incompatible_version(data, version):
    data["feature_version"] = version
    with pytest.raises(ValueError):
        ReplayEvent.model_validate(data)


def test_cutoff_and_model(data):
    data["feature_version"] = "2026.1-h60-2026-06-01T00:00:00+00:00"
    event = ReplayEvent.model_validate(data)
    with pytest.raises(ValueError):
        event.prediction_body(model("2026.1-h60-rolling"))
    info = model(event.feature_version)
    with pytest.raises(ValueError):
        event.prediction_body(info.model_copy(update={"history_mode": "simulated"}))


def test_calendar_and_horizon(data):
    for instant in ["2026-06-30T21:15:00", "2026-06-30T21:15:01Z", "2026-06-30T23:15:00Z"]:
        data["payload"]["decision_utc"] = instant
        with pytest.raises(ValueError):
            ReplayEvent.model_validate(data)


def test_unknown_route(data):
    data["payload"].update(departure_airport=None, prior_route_flights=None)
    event = ReplayEvent.model_validate(data)
    assert decode(*encode(event)) == event
    data["payload"]["prior_route_flights"] = 1
    with pytest.raises(ValueError):
        ReplayEvent.model_validate(data)


def test_corrupt_message(data):
    key, raw = encode(ReplayEvent.model_validate(data))
    duplicate = b'{"movement_id":42,' + raw[1:]
    for value in (b"\xff", b"[]", b"x" * (MAX_BYTES + 1), duplicate):
        with pytest.raises(ValueError):
            decode(key, value)
    with pytest.raises(ValueError):
        decode(b"bad", raw)
    assert decode(key, json.dumps(data).encode()).movement_id == 42


def test_simulated_round_trip_and_revocation(data, monkeypatch):
    version = "2026.1-h60-rolling-simlag60"
    data["feature_version"] = version
    monkeypatch.setenv("DST_ENV", "test")
    monkeypatch.setenv("DST_PRODUCTION_ENABLED", "0")
    monkeypatch.delenv("DST_STREAMING_ALLOW_SIMULATED", raising=False)
    with pytest.raises(ValueError):
        ReplayEvent.model_validate(data)
    monkeypatch.setenv("DST_STREAMING_ALLOW_SIMULATED", "1")
    event = ReplayEvent.model_validate(data)
    key, raw = encode(event)
    assert decode(key, raw) == event
    simulated = model(version).model_copy(update={"history_mode": "simulated"})
    assert event.prediction_body(simulated) == event.payload.model_dump(mode="json")
    with pytest.raises(ValueError):
        event.prediction_body(model(version))
    with pytest.raises(ValueError):
        ReplayEvent.model_validate({**data, "feature_version": version + "0"})
    monkeypatch.setenv("DST_PRODUCTION_ENABLED", "1")
    with pytest.raises(ValueError):
        decode(key, raw)
    with pytest.raises(ValueError):
        encode(event)
    with pytest.raises(ValueError):
        event.prediction_body(simulated)
