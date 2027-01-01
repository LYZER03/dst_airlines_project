"""Évaluation sur prédictions synthétiques, sans entraînement."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pandas as pd
import pytest

from ml.v2 import evaluation
from ml.v2.extract import Dataset
from pipelines.batch.gold.features import MODEL_COLUMNS


@pytest.fixture
def case():
    times = pd.date_range("2026-07-01", periods=6, tz="UTC")
    meta = pd.DataFrame(
        {"movement_id": range(6), "decision_utc": times, "feature_version": "2026.1-h60-rolling"}
    )

    def part(start, end):
        subset = meta.iloc[start:end].copy()
        x = pd.DataFrame(1, index=subset.index, columns=MODEL_COLUMNS)
        x["direction"] = ["arrival" if i < 4 else "departure" for i in subset.index]
        minutes = pd.Series([0, 20, -1, 15, 16, 40]).iloc[start:end]
        return Dataset(x, (minutes > 15).astype(int), minutes, subset)

    split = SimpleNamespace(train=part(0, 1), validation=part(1, 2), test=part(2, 6))
    clf = MagicMock()
    clf.classes_ = np.array([1, 0])
    clf.predict.return_value = np.array([0, 1, 1, 0])
    clf.predict_proba.return_value = np.array([[0.1, 0.9], [0.6, 0.4], [0.9, 0.1], [0.3, 0.7]])
    reg = MagicMock()
    reg.predict.return_value = np.array([0, 14, 18, 38])
    selection = SimpleNamespace(
        classifier=clf, regressor=reg, classifier_name="logistic", regressor_name="ridge"
    )
    return selection, split


def test_metrics_by_direction(case):
    models, split = case
    scores = evaluation.evaluate_final(models, split)["metrics"]
    overall = scores["overall"]
    assert overall["confusion_matrix"] == [[1, 1], [1, 1]]
    assert overall["f1"] == 0.5
    assert overall["roc_auc"] == 0.75
    assert overall["mae_minutes"] == 1.5
    assert overall["rmse_minutes"] == pytest.approx(np.sqrt(2.5))
    assert overall["bias_minutes"] == 0
    assert scores["arrival"]["recall"] is None
    assert scores["departure"]["roc_auc"] is None
    assert scores["departure"]["support"] == 2
    models.classifier.fit.assert_not_called()
    models.regressor.fit.assert_not_called()


def test_absent_direction(case):
    models, split = case
    split.test.X["direction"] = "arrival"
    assert evaluation.evaluate_final(models, split)["metrics"]["departure"] == {"support": 0}


@pytest.mark.parametrize("column", ["decision_utc", "movement_id", "feature_version"])
def test_contamination(case, column):
    models, split = case
    value = split.train.metadata[column].iloc[0] if column != "feature_version" else "other"
    split.test.metadata.loc[2, column] = value
    with pytest.raises(ValueError):
        evaluation.evaluate_final(models, split)
    models.classifier.predict.assert_not_called()


def test_importance_on_validation_only(case, monkeypatch):
    models, split = case
    results = SimpleNamespace(importances_mean=np.arange(9), importances_std=np.zeros(9))
    mock = MagicMock(return_value=results)
    monkeypatch.setattr(evaluation, "permutation_importance", mock)
    report = evaluation.explain_validation(models, SimpleNamespace(validation=split.validation))
    assert mock.call_count == 2
    assert all(call.args[1] is split.validation.X for call in mock.call_args_list)
    assert report["f1_drop"][0]["feature"] == MODEL_COLUMNS[-1]
    assert len(report["mae_increase_minutes"]) == 9


def test_no_predicted_delays(case):
    models, split = case
    models.classifier.predict.return_value = np.zeros(4, dtype=int)
    scores = evaluation.evaluate_final(models, split)["metrics"]
    assert scores["overall"]["precision"] is None
    assert scores["overall"]["f1"] == 0
    assert scores["arrival"]["f1"] is None
