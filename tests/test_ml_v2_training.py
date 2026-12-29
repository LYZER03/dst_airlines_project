"""Contrats d'entraînement sur données synthétiques, sans accès externe."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

from ml.v2 import training
from ml.v2.extract import Dataset
from pipelines.batch.gold.features import MODEL_COLUMNS


def sample():
    minutes = pd.Series([-10.0, 15.0, 16.0, 31.0, 40.0, 2.0])
    x = pd.DataFrame(
        {
            "direction": ["arrival", "departure"] * 3,
            "departure_airport": ["FIH", "CDG"] * 3,
            "arrival_airport": ["CDG", "MAD"] * 3,
            "scheduled_hour_utc": list(range(6)),
            "scheduled_isodow_utc": 1,
            "scheduled_month_utc": 12,
            "prior_route_flights": 0,
            "prior_route_avg_delay_minutes": np.nan,
            "prior_route_delay_rate": np.nan,
        },
        columns=MODEL_COLUMNS,
    )
    times = pd.date_range("2026-12-21", periods=6, freq="h", tz="UTC")
    return Dataset(x, (minutes > 15).astype(int), minutes, pd.DataFrame({"decision_utc": times}))


def test_independent_pipelines():
    models = training.build_candidates(include_xgboost=False)
    assert set(models.classifiers) == {"dummy", "logistic", "random_forest"}
    assert set(models.regressors) == {"dummy", "ridge", "random_forest"}
    pipes = [*models.classifiers.values(), *models.regressors.values()]
    assert len({id(p.named_steps["prep"]) for p in pipes}) == len(pipes)
    assert all(not hasattr(p.named_steps["prep"], "transformers_") for p in pipes)


def test_month_excluded_only_from_classifiers():
    x = sample().X.assign(scheduled_month_utc=[6, 7] * 3)
    other = x.assign(scheduled_month_utc=12)
    models = training.build_candidates(include_xgboost=False)
    for pipe in models.classifiers.values():
        prep = pipe["prep"].fit(x)
        assert tuple(prep.feature_names_in_) == MODEL_COLUMNS
        np.testing.assert_array_equal(prep.transform(x), prep.transform(other))
    for pipe in models.regressors.values():
        prep = pipe["prep"].fit(x)
        assert "numeric__scheduled_month_utc" in prep.get_feature_names_out()
        assert not np.array_equal(prep.transform(x), prep.transform(other))


def test_xgboost_configuration():
    models = training.build_candidates()
    assert models.classifiers["xgboost"].named_steps["model"].objective == "binary:logistic"
    assert models.regressors["xgboost"].named_steps["model"].objective == "reg:squarederror"


def test_fit_accesses_train_only(monkeypatch):
    train = sample()
    candidates = training.Candidates({"classifier": MagicMock()}, {"regressor": MagicMock()})
    monkeypatch.setattr(training, "build_candidates", lambda **kwargs: candidates)
    result = training.fit_candidates(SimpleNamespace(train=train))
    result.classifiers["classifier"].fit.assert_called_once_with(train.X, train.y_class)
    result.regressors["regressor"].fit.assert_called_once_with(train.X, train.y_minutes)


def test_baselines_and_unseen_category():
    train = sample()
    models = training.fit_candidates(SimpleNamespace(train=train), include_xgboost=False)
    unseen = train.X.iloc[:1].copy()
    unseen["departure_airport"] = "NCE"
    assert models.regressors["dummy"].predict(unseen)[0] == 15.5
    for classifier in models.classifiers.values():
        probabilities = classifier.predict_proba(unseen)
        assert probabilities.shape == (1, 2)
        assert np.isclose(probabilities.sum(), 1)
    for regressor in models.regressors.values():
        assert np.isfinite(regressor.predict(unseen)).all()


@pytest.mark.parametrize("case", ["leak", "threshold", "one_class", "infinite", "index"])
def test_invalid_training_data(case, monkeypatch):
    data = sample()
    if case == "leak":
        data.X["delay_minutes"] = data.y_minutes
    elif case == "threshold":
        data.y_class.iloc[1] = 1
    elif case == "one_class":
        data.y_class.iloc[:] = 0
    elif case == "infinite":
        data.y_minutes.iloc[0] = np.inf
    else:
        data.y_minutes.index = data.y_minutes.index[::-1]
    factory = MagicMock()
    monkeypatch.setattr(training, "build_candidates", factory)
    with pytest.raises(ValueError):
        training.fit_candidates(SimpleNamespace(train=data))
    factory.assert_not_called()
