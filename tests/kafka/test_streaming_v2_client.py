import json
import os
from unittest.mock import patch

import pytest
import requests

from pipelines.streaming.v2.contracts import ReplayEvent
from pipelines.streaming.v2.prediction_client import PredictionClient, PredictionError

INFO = {
    "classifier": "logistic",
    "regressor": "ridge",
    "history_mode": "strict",
    "feature_version": "2026.1-h60-rolling",
    "horizon_minutes": 60,
}
RESULT = {
    "model": INFO,
    "is_delayed_prediction": False,
    "delay_probability": 0.21,
    "predicted_delay_minutes": -3.0,
}
LOGIN = {"access_token": "mock.test.token", "token_type": "bearer"}


def response(data, status=200):
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps(data).encode()
    result._content_consumed = True
    return result


@pytest.fixture
def offline():
    env = {
        "DST_ENV": "test",
        "DST_BACKEND_TEST_PORT": "8000",
        "DST_PREDICTION_TEST_PORT": "8001",
        "DST_STREAMING_TEST_EMAIL": "test@example.invalid",
        "DST_STREAMING_TEST_PASSWORD": "fake-only",
    }
    with patch.dict(os.environ, env, clear=True), patch("requests.Session.request") as request:
        yield request


@pytest.fixture
def event():
    return ReplayEvent.model_validate(
        {
            "schema_version": "2.0",
            "event_type": "cdg.historical.prediction",
            "movement_id": 42,
            "target_date": "2026-07-14",
            "feature_version": INFO["feature_version"],
            "payload": {
                "direction": "departure",
                "departure_airport": "CDG",
                "arrival_airport": "AMS",
                "scheduled_utc": "2026-07-14T09:00:00Z",
                "decision_utc": "2026-07-14T08:00:00Z",
                "prior_route_flights": 0,
                "prior_route_avg_delay_minutes": None,
                "prior_route_delay_rate": None,
            },
        }
    )


def test_protocol(offline, event):
    offline.side_effect = [response(data) for data in (LOGIN, INFO, RESULT, RESULT)]
    with PredictionClient() as client:
        offline.assert_not_called()
        assert client.predict(event).predicted_delay_minutes == -3
        client.predict(event)
    login, info, predict, again = offline.call_args_list
    assert login.args == ("POST", "http://127.0.0.1:8000/login")
    assert "Authorization" not in login.kwargs["headers"]
    assert info.args == ("GET", "http://127.0.0.1:8001/v2/model/info")
    assert predict.args == ("POST", "http://127.0.0.1:8001/v2/predict")
    assert predict.kwargs["json"] == event.payload.model_dump(mode="json")
    assert again.kwargs["headers"]["Authorization"] == "Bearer mock.test.token"
    assert all(not call.kwargs["allow_redirects"] for call in offline.call_args_list)
    with pytest.raises(PredictionError):
        client.predict(event)


def test_refresh_once(offline, event):
    offline.side_effect = [
        response(LOGIN),
        response(INFO),
        response({}, 401),
        response({**LOGIN, "access_token": "new.test.token"}),
        response(RESULT),
    ]
    with PredictionClient() as client:
        client.predict(event)
    assert offline.call_args.kwargs["headers"]["Authorization"] == "Bearer new.test.token"
    assert "Authorization" not in offline.call_args_list[3].kwargs["headers"]


def test_repeated_401(offline):
    offline.side_effect = [response(LOGIN), response({}, 401), response(LOGIN), response({}, 401)]
    with PredictionClient() as client, pytest.raises(PredictionError) as error:
        client.model_info()
    assert error.value.status == 401
    assert offline.call_count == 4


@pytest.mark.parametrize("status", [302, 403, 422, 429, 503])
def test_no_retry_or_body_leak(offline, status):
    offline.side_effect = [response(LOGIN), response({"detail": "private"}, status)]
    with PredictionClient() as client, pytest.raises(PredictionError) as error:
        client.model_info()
    assert error.value.status == status
    assert "private" not in str(error.value)
    assert offline.call_count == 2


def test_wrong_horizon(offline, event):
    offline.side_effect = [response(LOGIN), response({**INFO, "horizon_minutes": 30})]
    with PredictionClient() as client, pytest.raises(PredictionError):
        client.predict(event)
    assert offline.call_count == 2


@pytest.mark.parametrize(
    "change",
    [{"model": {**INFO, "regressor": "dummy"}}, {"delay_probability": 2.0}],
)
def test_incompatible_result(offline, event, change):
    offline.side_effect = [response(LOGIN), response(INFO), response({**RESULT, **change})]
    with PredictionClient() as client, pytest.raises(PredictionError):
        client.predict(event)


def test_invalid_login(offline):
    offline.return_value = response({**LOGIN, "access_token": "invalid"})
    with PredictionClient() as client, pytest.raises(PredictionError):
        client.model_info()
    offline.assert_called_once()


def test_timeout(offline):
    offline.side_effect = requests.Timeout("private")
    with PredictionClient() as client, pytest.raises(PredictionError) as error:
        client.model_info()
    assert "private" not in str(error.value)
    offline.assert_called_once()


@pytest.mark.parametrize(
    "name,value",
    [("DST_ENV", "production"), ("DST_PRODUCTION_ENABLED", "1"), ("DST_BACKEND_TEST_PORT", "0")],
)
def test_guards(offline, name, value):
    os.environ[name] = value
    with pytest.raises(PredictionError):
        PredictionClient()
    offline.assert_not_called()


def test_simulated_prediction_and_cached_info(offline, event, monkeypatch):
    version = "2026.1-h60-rolling-simlag60"
    monkeypatch.setenv("DST_PRODUCTION_ENABLED", "0")
    monkeypatch.setenv("DST_STREAMING_ALLOW_SIMULATED", "1")
    info = {**INFO, "history_mode": "simulated", "feature_version": version}
    sample = ReplayEvent.model_validate({**event.model_dump(), "feature_version": version})
    offline.side_effect = [response(LOGIN), response(info), response({**RESULT, "model": info})]
    with PredictionClient() as client:
        assert client.predict(sample).model.history_mode == "simulated"
        with pytest.raises(PredictionError):
            client.predict(event)
        monkeypatch.delenv("DST_STREAMING_ALLOW_SIMULATED")
        with pytest.raises(PredictionError):
            client.model_info()
        assert offline.call_count == 3
