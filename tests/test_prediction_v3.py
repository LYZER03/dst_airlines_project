import hashlib
import json
from unittest.mock import patch

import joblib
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.ensemble import RandomForestClassifier, HistGradientBoostingRegressor

from ml.v3.training import pipeline
from ml.v31.search import pipeline as cyclic
from services.prediction.v3 import app as service

FLIGHT = dict(
    direction="arrival",
    departure_airport="JFK",
    arrival_airport="CDG",
    scheduled_utc="2026-12-07T01:00:00+02:00",
    decision_utc="2026-12-06T22:00:00Z",
)
THRESHOLD = 0.3006753986198255


@pytest.fixture
def archive(tmp_path, monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-only" * 8)
    monkeypatch.setenv("DST_ML_V3_ARCHIVE", str(tmp_path))
    (tmp_path / "models").mkdir()
    (tmp_path / "reports").mkdir()
    x = pd.concat([service.Flight(**FLIGHT).frame()] * 10, ignore_index=True)
    clf = pipeline(
        RandomForestClassifier(n_estimators=2, bootstrap=False, random_state=1), False
    ).fit(x, [0, 1, 1, 0, 0] * 2)
    reg = cyclic(HistGradientBoostingRegressor(loss="quantile", quantile=0.5, max_iter=2)).fit(
        x, [-3] * 10
    )
    s = dict(mode="retrospective", feature_version="2026.1-h60-rolling", horizon_minutes=60)
    for key, file, model in [
        ("classifier", "classification", clf),
        ("regressor", "regression", reg),
    ]:
        path = tmp_path / "models" / (file + ".joblib")
        joblib.dump(model, path, compress=3)
        s[key] = dict(
            name=type(model[-1]).__name__, sha256=hashlib.sha256(path.read_bytes()).hexdigest()
        )
    s["classifier"]["threshold"] = THRESHOLD
    s["regressor"]["quantile"] = 0.5
    raw = json.dumps(s).encode()
    (tmp_path / "reports/selection.json").write_bytes(raw)
    monkeypatch.setattr(service, "SELECTION_SHA", hashlib.sha256(raw).hexdigest())
    return tmp_path


def test_replay(archive):
    from services.backend.auth import create_access_token

    token = create_access_token({"sub": "agent@dst.com", "role": "user"})
    with TestClient(service.app) as c:
        assert c.get("/health").status_code == 200
        assert c.get("/v3/model/info").status_code in (401, 403)
        assert (
            c.post(
                "/v3/predict", json=FLIGHT, headers={"Authorization": "Bearer invalid"}
            ).status_code
            == 401
        )
        c.headers.update({"Authorization": "Bearer " + token})
        info = c.get("/v3/model/info").json()
        assert info["mode"] == "retrospective" and info["threshold"] == THRESHOLD
        assert c.get("/v2/model/info").status_code == 404
        result = c.post("/v3/predict", json=FLIGHT).json()
        assert result["delay_probability"] == pytest.approx(0.4)
        assert result["is_delayed_prediction"] is True
        assert result["predicted_delay_minutes"] == -3
        assert result["model"] == info
        for change in (
            dict(direction="departure"),
            dict(actual_utc=None),
            dict(prior_route_flights=1),
            dict(decision_utc=FLIGHT["scheduled_utc"]),
            dict(scheduled_utc="2026-12-06T23:00:00"),
        ):
            assert c.post("/v3/predict", json=FLIGHT | change).status_code == 422
        with patch.object(
            service.app.state.models[1], "predict_proba", return_value=[[1 - THRESHOLD, THRESHOLD]]
        ):
            assert c.post("/v3/predict", json=FLIGHT).json()["is_delayed_prediction"] is True
        with patch.object(service.app.state.models[1], "predict_proba", return_value=[[0.8, 0.2]]):
            assert c.post("/v3/predict", json=FLIGHT).json()["is_delayed_prediction"] is False
        with patch.object(service.app.state.models[2], "predict", return_value=[float("nan")]):
            assert c.post("/v3/predict", json=FLIGHT).status_code == 503


def test_features():
    x = service.Flight(**(FLIGHT | dict(departure_airport=None))).frame()
    assert x.iloc[0].tolist() == ["arrival", "__MISSING__", "CDG", 23, 7, 12]


@pytest.mark.parametrize(
    "file", ["reports/selection.json", "models/classification.joblib", "models/regression.joblib"]
)
def test_corrupt_archive(archive, file):
    (archive / file).write_bytes(b"corrupt")
    with (
        patch.object(joblib, "load") as loader,
        pytest.raises(ValueError, match="SHA256"),
        TestClient(service.app),
    ):
        pass
    loader.assert_not_called()
