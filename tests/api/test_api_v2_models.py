"""Chargeur V2 avec désérialisation simulée. Aucun modèle réel requis."""

import json
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import Pipeline

from services.prediction.v2 import models


@pytest.fixture
def archive(tmp_path, monkeypatch):
    models._load.cache_clear()
    monkeypatch.setenv("DST_ML_V2_ARCHIVE", str(tmp_path))
    report = {
        "classifier": "logistic",
        "regressor": "ridge",
        "feature_version": "2026.1-h60-rolling",
        "configuration": {"horizon_minutes": 60, "simulated_lag_minutes": None},
    }
    meta = {
        **report,
        "history_mode": "strict",
        "source": "dst_gold.gold_ml_features_v2 + dst_gold.gold_movements",
        "target": "delay_minutes > 15",
        "features": list(models.MODEL_COLUMNS),
        "versions": {"scikit-learn": models.version("scikit-learn")},
    }
    (tmp_path / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    (tmp_path / "evaluation.json").write_text(json.dumps(report), encoding="utf-8")
    for filename in ("classifier.joblib", "regressor.joblib"):
        (tmp_path / filename).touch()
    loader = MagicMock()
    monkeypatch.setattr(models.joblib, "load", loader)
    yield tmp_path, loader
    models._load.cache_clear()


def fake_pipeline(model):
    pipe = MagicMock(spec=Pipeline)
    pipe.named_steps = {"prep": object(), "model": model}
    pipe.feature_names_in_ = list(models.MODEL_COLUMNS)
    pipe.classes_ = [0, 1]
    return pipe


def test_cache_and_pair(archive, monkeypatch):
    _, loader = archive
    monkeypatch.setattr(models, "check_is_fitted", MagicMock())
    loader.side_effect = [fake_pipeline(LogisticRegression()), fake_pipeline(Ridge())]
    pair = models.get_models()
    assert pair.info.horizon_minutes == 60
    assert models.get_models() is pair
    assert loader.call_count == 2


@pytest.mark.parametrize(
    "change",
    [
        {"history_mode": "simulated"},
        {"target": "demo"},
        {"features": ["actual_utc"]},
        {"versions": {"scikit-learn": "unknown"}},
        {"feature_version": "2026.1-h30-rolling"},
        {"classifier": "random_forest"},
    ],
)
def test_incompatible_metadata_before_load(archive, change):
    root, loader = archive
    filename = root / "metadata.json"
    meta = json.loads(filename.read_text(encoding="utf-8"))
    filename.write_text(json.dumps({**meta, **change}), encoding="utf-8")
    with pytest.raises(HTTPException) as exc:
        models.get_models()
    assert exc.value.status_code == 503
    loader.assert_not_called()


def test_no_configuration(archive, monkeypatch):
    _, loader = archive
    monkeypatch.delenv("DST_ML_V2_ARCHIVE")
    with pytest.raises(HTTPException) as exc:
        models.get_models()
    assert exc.value.status_code == 503
    loader.assert_not_called()


def test_missing_regressor(archive):
    root, loader = archive
    (root / "regressor.joblib").unlink()
    with pytest.raises(HTTPException) as exc:
        models.get_models()
    assert exc.value.status_code == 503
    loader.assert_not_called()


def test_corrupt_file_does_not_expose_details(archive):
    _, loader = archive
    loader.side_effect = ValueError("internal detail")
    with pytest.raises(HTTPException) as exc:
        models.get_models()
    assert exc.value.status_code == 503
    assert "internal detail" not in exc.value.detail
    assert models._load.cache_info().currsize == 0


def test_wrong_feature_order(archive, monkeypatch):
    _, loader = archive
    monkeypatch.setattr(models, "check_is_fitted", MagicMock())
    pipe = fake_pipeline(LogisticRegression())
    pipe.feature_names_in_.reverse()
    loader.return_value = pipe
    with pytest.raises(HTTPException) as exc:
        models.get_models()
    assert exc.value.status_code == 503
    assert models._load.cache_info().currsize == 0


def simulated_archive(root, lag=60):
    for name in ("evaluation.json", "metadata.json"):
        path = root / name
        data = json.loads(path.read_text(encoding="utf-8"))
        data["feature_version"] = "2026.1-h60-rolling-simlag60"
        data["configuration"]["simulated_lag_minutes"] = lag
        if name == "metadata.json":
            data["history_mode"] = "simulated"
        path.write_text(json.dumps(data), encoding="utf-8")


def test_simulated_archive_cache_revocation(archive, monkeypatch):
    root, loader = archive
    simulated_archive(root)
    monkeypatch.setenv("DST_ENV", "test")
    monkeypatch.setenv("DST_PRODUCTION_ENABLED", "0")
    monkeypatch.delenv("DST_STREAMING_ALLOW_SIMULATED", raising=False)
    with pytest.raises(HTTPException) as exc:
        models.get_models()
    assert exc.value.status_code == 503
    loader.assert_not_called()
    monkeypatch.setenv("DST_STREAMING_ALLOW_SIMULATED", "1")
    monkeypatch.setattr(models, "check_is_fitted", MagicMock())
    loader.side_effect = [fake_pipeline(LogisticRegression()), fake_pipeline(Ridge())]
    pair = models.get_models()
    assert pair.info.history_mode == "simulated"
    assert models.get_models() is pair
    monkeypatch.setenv("DST_ENV", "production")
    with pytest.raises(HTTPException) as exc:
        models.get_models()
    assert exc.value.status_code == 503
    assert loader.call_count == 2


@pytest.mark.parametrize("lag", [None, 0, 30, "60", 60.0])
def test_wrong_simulated_lag_before_load(archive, monkeypatch, lag):
    root, loader = archive
    simulated_archive(root, lag)
    monkeypatch.setenv("DST_ENV", "test")
    monkeypatch.setenv("DST_PRODUCTION_ENABLED", "0")
    monkeypatch.setenv("DST_STREAMING_ALLOW_SIMULATED", "1")
    with pytest.raises(HTTPException) as exc:
        models.get_models()
    assert exc.value.status_code == 503
    loader.assert_not_called()
