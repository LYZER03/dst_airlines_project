"""Tests synthétiques de la sélection, indépendants du jeu de test final."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import joblib
import numpy as np
import pandas as pd
import pytest

from ml.v2 import tuning
from ml.v2.extract import Dataset
from pipelines.batch.gold.features import MODEL_COLUMNS


def sample(start, n):
    times = pd.date_range(start, periods=n, freq="2D", tz="UTC").repeat(2)
    index = pd.RangeIndex(100, 100 + len(times))
    x = pd.DataFrame(1, index=index, columns=MODEL_COLUMNS)
    minutes = pd.Series([-1, 16] * n, index=index)
    meta = pd.DataFrame(
        {
            "decision_utc": times,
            "actual_utc": times + pd.Timedelta(hours=2),
            "label_available_utc": times + pd.Timedelta(hours=3),
            "movement_id": [f"{start}-{i}" for i in index],
            "feature_version": "2026.1-h60-rolling",
        },
        index=index,
    )
    return Dataset(x, (minutes > 15).astype(int), minutes, meta)


def test_grouped_folds_and_unavailable_target():
    data = sample("2026-07-01", 8)
    data.metadata.loc[100, "label_available_utc"] = data.metadata.loc[104, "decision_utc"]
    folds = tuning.temporal_folds(data)
    assert len(folds) == 3
    assert 0 not in folds[0][0]
    assert 0 in folds[1][0]
    for fit, score in folds:
        cutoff = data.metadata.iloc[score]["decision_utc"].min()
        assert (data.metadata.iloc[fit]["label_available_utc"] < cutoff).all()
        assert (data.metadata.iloc[fit]["decision_utc"] < cutoff).all()
        assert (data.metadata.iloc[score]["decision_utc"].value_counts() == 2).all()


def test_no_fallback_for_empty_or_short_history():
    with pytest.raises(ValueError, match="insuffisantes"):
        tuning.temporal_folds(sample("2026-07-01", 3))
    data = sample("2026-07-01", 8)
    data.metadata["label_available_utc"] = pd.Timestamp("2026-12-01", tz="UTC")
    with pytest.raises(ValueError, match="Pli"):
        tuning.temporal_folds(data)


def test_no_final_test_access(monkeypatch):
    split = SimpleNamespace(train=sample("2026-07-01", 8), validation=sample("2026-08-01", 2))

    def search(name, pipe, x, y, folds, scoring, iterations, seed):
        assert x is split.train.X
        fitted = MagicMock()
        outputs = {
            "dummy": [0, 0],
            "random_forest": [0, 0],
            "logistic": [0, 1],
            "ridge": [-1, 16],
        }
        fitted.predict.return_value = np.array(outputs[name] * 2)
        return fitted, {}, None

    monkeypatch.setattr(tuning, "_search", search)
    result = tuning.tune_and_select(split, include_xgboost=False)
    assert result.classifier_name == "logistic"
    assert result.regressor_name == "ridge"
    assert len(result.scores) == 6
    result.classifier.predict.assert_called_once_with(split.validation.X)


def test_fixed_pair_roundtrip(tmp_path):
    split = SimpleNamespace(train=sample("2026-07-01", 8), validation=sample("2026-08-01", 2))
    for part in (split.train, split.validation):
        part.X["direction"] = ["arrival", "departure"] * (len(part.X) // 2)
        part.X["departure_airport"] = ["NCE", "CDG"] * (len(part.X) // 2)
        part.X["arrival_airport"] = ["CDG", "NCE"] * (len(part.X) // 2)
        part.X["scheduled_hour_utc"] = [0, 6] * (len(part.X) // 2)
    result = tuning.tune_and_select(split, fixed_pair=True)
    assert (result.classifier_name, result.regressor_name) == ("logistic", "xgboost")
    clf, reg = result.classifier, result.regressor
    x = split.validation.X
    base = reg["prep"].transform(x)
    enriched = clf["prep"].transform(x)
    month = "numeric__scheduled_month_utc"
    names = reg["prep"].get_feature_names_out()
    assert month in names and month not in clf["prep"].get_feature_names_out()
    np.testing.assert_allclose(enriched[:, :-4], base[:, names != month])
    np.testing.assert_allclose(enriched[:2, -4:], [[0, 1, 0, 1], [1, 0, 0, 1]], atol=1e-10)
    params = clf["model"].get_params()
    assert params["class_weight"] == "balanced"
    assert params["alpha"] == 0.1 if "alpha" in params else params["C"] == 10.0
    assert reg["model"].objective == "reg:quantileerror"
    assert reg["model"].get_params()["quantile_alpha"] == 0.5
    for name, pipe in (("classifier", clf), ("regressor", reg)):
        path = tmp_path / (name + ".joblib")
        joblib.dump(pipe, path)
        loaded = joblib.load(path)
        assert tuple(loaded.feature_names_in_) == MODEL_COLUMNS
        assert list(loaded.named_steps) == ["prep", "model"]
        np.testing.assert_allclose(loaded.predict(x), pipe.predict(x))
        if name == "classifier":
            other = x.assign(scheduled_month_utc=12)
            np.testing.assert_array_equal(loaded.predict_proba(x), loaded.predict_proba(other))


def test_reject_overlap():
    data = sample("2026-07-01", 8)
    with pytest.raises(ValueError, match="temporelle"):
        tuning.tune_and_select(SimpleNamespace(train=data, validation=data))


def test_search_budget_and_refit(monkeypatch):
    search = MagicMock()
    search.return_value.best_score_ = -4.5
    monkeypatch.setattr(tuning, "RandomizedSearchCV", search)
    data = sample("2026-07-01", 8)
    folds = tuning.temporal_folds(data)
    _, _, cv = tuning._search(
        "ridge", MagicMock(), data.X, data.y_minutes, folds, "neg_mean_absolute_error", 50, 42
    )
    assert cv == -4.5
    assert search.call_args.kwargs["n_iter"] == 5
    assert search.call_args.kwargs["cv"] is folds
    assert search.call_args.kwargs["refit"] is True
