"""Contrats des applications, sans service externe."""

import json
from unittest.mock import Mock, patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from ml.v1 import inference
from shared.config import META_PATH

FLIGHT = {
    "callsign": "AF1",
    "arrival_hour": 0,
    "day_of_week": 6,
    "month": 1,
    "visibility_m": 600,
    "wind_gusts_kmh": 55,
    "hourly_flight_count": 0,
    "route_delay_rate_30d": 0.0,
    "aircraft_delay_rate_7d": 0.0,
}


@pytest.fixture
def backend(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-only" * 5)
    from services.backend import auth, main

    monkeypatch.setattr(auth, "SECRET_KEY", "test-only" * 5)
    monkeypatch.setattr(
        auth,
        "FAUSSE_BDD_UTILISATEURS",
        {
            "agent@dst.com": {"mdp": "LocalTest1", "role": "user"},
            "admin@dst.com": {"mdp": "LocalTest1", "role": "admin"},
        },
    )
    return TestClient(main.app)


@pytest.fixture
def dashboard():
    with (
        patch("shared.database.get_postgres_engine", side_effect=RuntimeError("offline")),
        patch("ml.v1.inference.load_classifier", return_value=(None, None)),
    ):
        from apps.dashboard import main
    return main


def test_protected_routes(backend):
    for path in (
        "/users/me",
        "/admin/logs",
        "/flights/alerts",
        "/stats/overview",
        "/flights/historical",
        "/predictions/live",
        "/predictions/stats",
        "/weather/latest",
    ):
        assert backend.get(path).status_code in (401, 403)


@pytest.mark.parametrize("role,status", [("agent", 403), ("admin", 200)])
def test_roles(backend, role, status):
    email = f"{role}@dst.com"
    response = backend.post("/login", json={"email": email, "password": "LocalTest1"})
    assert response.status_code == 200
    headers = {"Authorization": "Bearer " + response.json()["access_token"]}
    assert backend.get("/users/me", headers=headers).json()["email"] == email
    assert backend.get("/admin/logs", headers=headers).status_code == status
    assert backend.get("/flights/historical?limit=501", headers=headers).status_code == 422


def test_backend_unavailable(backend):
    with (
        patch("services.backend.main.get_postgres_engine", side_effect=RuntimeError),
        patch("services.backend.main.get_mongo_client", side_effect=RuntimeError),
    ):
        assert backend.get("/health").json() == {
            "status": "degraded",
            "mongodb": False,
            "postgres": False,
        }


def test_prediction_without_model(monkeypatch):
    from services.prediction import main

    monkeypatch.setattr(main, "model", None)
    client = TestClient(main.app)
    assert client.get("/health").json()["status"] == "degraded"
    assert client.post("/predict", json=FLIGHT).status_code == 503
    assert client.post("/predict", json={**FLIGHT, "arrival_hour": 24}).status_code == 422


def test_prediction_preserves_zeros_and_order(monkeypatch):
    from services.prediction import main

    model = Mock()
    model.predict.return_value = [True]
    model.predict_proba.return_value = [[0.2, 0.8]]
    meta = json.loads(META_PATH.read_text())
    monkeypatch.setattr(main, "model", model)
    monkeypatch.setattr(main, "meta", meta)
    result = TestClient(main.app).post("/predict", json=FLIGHT)
    assert result.json() == {
        "callsign": "AF1",
        "is_delayed_prediction": True,
        "delay_probability": 0.8,
    }
    X = model.predict.call_args.args[0]
    assert list(X) == meta["all_features"]
    for field in (
        "arrival_hour",
        "hourly_flight_count",
        "route_delay_rate_30d",
        "aircraft_delay_rate_7d",
        "is_lvp",
        "is_high_wind",
    ):
        assert X.at[0, field] == 0
    assert X.at[0, "is_weekend"] == 1


def test_same_features_for_dash_and_api(dashboard, monkeypatch):
    from apps.dashboard.pages import predictor
    from services.prediction import main

    meta = json.loads(META_PATH.read_text())
    monkeypatch.setattr(predictor, "meta", meta)
    monkeypatch.setattr(main, "meta", meta)
    payload = {
        **FLIGHT,
        **{k: meta["defaults"][k] for k in ("route_delay_rate_30d", "aircraft_delay_rate_7d")},
    }
    api = main.build_features(payload)
    dash = predictor.build_feature_row(0, 6, 1, None, 600, 55, 0, None)
    pd.testing.assert_frame_equal(api, dash)


def test_incompatible_metadata(tmp_path, monkeypatch):
    fake = tmp_path / "model.pkl"
    fake.touch()
    monkeypatch.setattr(inference, "CLASSIFIER_PATH", fake)
    with patch("ml.v1.inference.joblib.load", return_value=Mock(feature_names_in_=["other"])):
        assert inference.load_classifier() == (None, None)


def test_dashboard_tabs_and_callbacks(dashboard):
    client = dashboard.app.server.test_client()
    assert client.get("/_dash-layout").status_code == 200
    assert len(dashboard.app.callback_map) == 3
    for name in ("overview", "delays", "ml", "predict", "live"):
        response = client.post(
            "/_dash-update-component",
            json={
                "output": "tab-content.children",
                "outputs": {"id": "tab-content", "property": "children"},
                "inputs": [{"id": "main-tabs", "property": "active_tab", "value": "tab-" + name}],
                "changedPropIds": ["main-tabs.active_tab"],
                "state": [],
            },
        )
        assert response.status_code == 200
        assert "Onglet non trouvé" not in str(
            response.get_json()["response"]["tab-content"]["children"]
        )
    assert dashboard.predict_delay(1, 8, 2, 6, "Clear", 9000, 20, 40, "LHR") is not None


def test_gold_targets_not_resimulated(dashboard):
    from apps.dashboard.data import prepare_display

    original = pd.DataFrame({"delay_minutes": [16, 0], "is_delayed_15": [True, False]})
    frame, _, source = prepare_display(original)
    assert source == "Gold"
    assert frame["delay_min"].tolist() == [16, 0]
    assert frame["is_delayed"].tolist() == [1, 0]
    assert "delay_min" not in original


def test_live_table_with_a_prediction(dashboard):
    live = pd.DataFrame(
        [{**FLIGHT, "received_at": "2025-09-10T12:34:56Z", "is_delayed": True, "delay_proba": 0.92}]
    )
    with patch("apps.dashboard.pages.live.load_live_predictions", return_value=live):
        _, table, message = dashboard.refresh_live(0)
    assert "12:34:56" in message
    assert "AF1" in str(table)


def test_prediction_without_metadata_preserves_legacy_columns():
    frame = inference.feature_row(FLIGHT, None)
    assert frame.columns.tolist() == [
        "wind_kmh",
        "temp_c",
        "daily_flight_count",
        "duration_min",
        "origin_airport",
        "hourly_flight_count",
        "visibility_m",
        "route_delay_rate_30d",
        "aircraft_delay_rate_7d",
        "wind_gusts_kmh",
        "arrival_hour",
        "arrival_hour_sin",
        "arrival_hour_cos",
        "day_sin",
        "day_cos",
        "month_sin",
        "month_cos",
        "is_lvp",
        "is_high_wind",
        "is_peak_hour",
        "is_weekend",
        "is_holiday",
    ]
