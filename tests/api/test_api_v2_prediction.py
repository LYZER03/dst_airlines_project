"""Tests HTTP sans charger les fichiers Joblib ni appeler une base."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from pipelines.batch.gold.features import MODEL_COLUMNS
from services.prediction.v2 import routes
from shared.api_v2 import ModelInfo

BODY = {
    "direction": "arrival",
    "departure_airport": "FIH",
    "arrival_airport": "CDG",
    "scheduled_utc": "2026-07-01T00:15:00+02:00",
    "decision_utc": "2026-06-30T21:15:00Z",
    "prior_route_flights": 0,
    "prior_route_avg_delay_minutes": None,
    "prior_route_delay_rate": None,
}


@pytest.fixture
def api(monkeypatch):
    app = FastAPI()
    app.include_router(routes.router)
    models = SimpleNamespace(
        info=ModelInfo(
            classifier="logistic",
            regressor="ridge",
            feature_version="2026.1-h60-rolling",
            history_mode="strict",
            horizon_minutes=60,
        ),
        classifier=MagicMock(),
        regressor=MagicMock(),
    )
    models.classifier.predict.return_value = [0]
    models.classifier.predict_proba.return_value = [[0.8, 0.2]]
    models.regressor.predict.return_value = [-3.5]
    loader = MagicMock(return_value=models)
    monkeypatch.setattr(routes, "get_models", loader)
    with TestClient(app) as client:
        yield client, loader, models


@pytest.fixture
def logged(api):
    api[0].app.dependency_overrides[routes.authorize] = lambda: {"role": "user"}
    return api


def test_auth_required(api):
    client, loader, _ = api
    assert client.get("/v2/model/info").status_code in (401, 403)
    assert client.post("/v2/predict", json=BODY).status_code in (401, 403)
    loader.assert_not_called()


def test_invalid_token(api, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-only" * 5)
    client, loader, _ = api
    response = client.get("/v2/model/info", headers={"Authorization": "Bearer invalid"})
    assert response.status_code == 401
    loader.assert_not_called()


def test_public_metadata_fields(logged):
    client, _, models = logged
    response = client.get("/v2/model/info")
    assert response.json() == models.info.model_dump()
    models.classifier.predict.assert_not_called()


def test_signed_prediction_and_columns(logged):
    client, _, models = logged
    response = client.post("/v2/predict", json=BODY)
    assert response.status_code == 200
    assert response.json() == {
        "is_delayed_prediction": False,
        "delay_probability": 0.2,
        "predicted_delay_minutes": -3.5,
        "model": models.info.model_dump(),
    }
    frame = models.classifier.predict.call_args.args[0]
    assert tuple(frame.columns) == MODEL_COLUMNS
    assert frame.iloc[0]["scheduled_hour_utc"] == 22
    assert frame.iloc[0]["prior_route_flights"] == 0
    assert frame["prior_route_delay_rate"].isna().all()
    assert models.regressor.predict.call_args.args[0] is frame


@pytest.mark.parametrize(
    "change",
    [
        {"decision_utc": "2026-06-30T21:45:00Z"},
        {"actual_utc": "2026-06-30T22:15:00Z"},
        {"is_delayed": True},
        {"prior_route_delay_rate": 0.6},
    ],
)
def test_invalid_input_never_predicts(logged, change):
    client, _, models = logged
    assert client.post("/v2/predict", json={**BODY, **change}).status_code == 422
    models.classifier.predict.assert_not_called()
    models.regressor.predict.assert_not_called()


@pytest.mark.parametrize("failure", ["absent", "probability", "nan", "internal"])
def test_unavailable_or_invalid_model(logged, failure):
    client, loader, models = logged
    if failure == "absent":
        loader.side_effect = HTTPException(503, "Indisponible")
    elif failure == "probability":
        models.classifier.predict_proba.return_value = [[0.2, 0.3]]
    elif failure == "nan":
        models.regressor.predict.return_value = [float("nan")]
    else:
        models.classifier.predict.side_effect = RuntimeError("internal detail")
    response = client.post("/v2/predict", json=BODY)
    assert response.status_code == 503
    assert "internal detail" not in response.text
