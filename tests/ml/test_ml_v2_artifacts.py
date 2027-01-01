"""Tests sur fichiers temporaires et client simulé, sans entraînement."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pandas as pd
import pytest

from ml.v2 import artifacts
from pipelines.batch.gold.features import MODEL_COLUMNS


@pytest.fixture
def case(tmp_path, monkeypatch):
    monkeypatch.setattr(artifacts, "_versions", lambda: {"python": "test"})
    version = "2026.1-h60-rolling"

    def part(day):
        stamp = pd.Timestamp(day, tz="UTC")
        meta = pd.DataFrame({"decision_utc": [stamp], "feature_version": [version]})
        return SimpleNamespace(metadata=meta, X=pd.DataFrame(1, index=[0], columns=MODEL_COLUMNS))

    split = SimpleNamespace(
        train=part("2026-07-01"),
        validation=part("2026-07-02"),
        test=part("2026-07-03"),
        excluded_train=1,
        excluded_validation=0,
    )
    selection = SimpleNamespace(
        classifier_name="logistic",
        regressor_name="ridge",
        classifier={"fixture": "classifier"},
        regressor={"fixture": "regressor"},
        scores=[],
    )
    instant = split.test.metadata["decision_utc"].iloc[0].isoformat()
    report = {
        "classifier": "logistic",
        "regressor": "ridge",
        "feature_version": version,
        "first_decision": instant,
        "last_decision": instant,
        "metrics": {
            "overall": {"support": 1, "roc_auc": None, "confusion_matrix": [[1, 0], [0, 0]]}
        },
    }
    return dict(
        selection=selection, split=split, evaluation=report, importance={}, output_dir=tmp_path
    )


def test_unique_local_archives(case, monkeypatch):
    client = MagicMock()
    monkeypatch.setattr(artifacts, "_client", client)
    first = artifacts.save_run(**case)
    second = artifacts.save_run(**case)
    client.assert_not_called()
    assert first["mlflow_run_id"] is None
    assert first["archive"] != second["archive"]
    folder = Path(first["archive"])
    assert {p.name for p in folder.iterdir()} == {
        "classifier.joblib",
        "regressor.joblib",
        "metadata.json",
        "evaluation.json",
        "validation_scores.json",
        "importance.json",
    }
    info = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
    assert info["history_mode"] == "strict"
    assert info["features"] == list(MODEL_COLUMNS)


def test_wrong_report(case):
    case["evaluation"]["classifier"] = "dummy"
    with pytest.raises(ValueError):
        artifacts.save_run(**case)
    assert not list(case["output_dir"].iterdir())


def test_failed_save_leaves_no_partial_run(case, monkeypatch):
    monkeypatch.setattr(artifacts.joblib, "dump", MagicMock(side_effect=OSError("disk")))
    with pytest.raises(OSError):
        artifacts.save_run(**case)
    assert not list(case["output_dir"].iterdir())


def test_optional_tracking(case, monkeypatch):
    client = MagicMock()
    client.get_experiment_by_name.return_value = None
    client.create_run.return_value.info.run_id = "run1"
    monkeypatch.setattr(artifacts, "_client", lambda root: client)
    result = artifacts.save_run(**case, tracking=True)
    assert result["mlflow_run_id"] == "run1"
    client.log_metric.assert_called_once_with("run1", "overall_support", 1.0)
    client.log_artifacts.assert_called_once_with("run1", result["archive"])
    client.set_terminated.assert_called_once_with("run1", status="FINISHED")


def test_failed_tracking_preserves_archive(case, monkeypatch):
    client = MagicMock()
    client.get_experiment_by_name.return_value = None
    client.create_run.return_value.info.run_id = "run2"
    client.log_artifacts.side_effect = OSError("disk")
    monkeypatch.setattr(artifacts, "_client", lambda root: client)
    with pytest.raises(RuntimeError, match="Archive locale"):
        artifacts.save_run(**case, tracking=True)
    client.set_terminated.assert_called_once_with("run2", status="FAILED")
    assert len(list(case["output_dir"].glob("*/classifier.joblib"))) == 1


def test_only_winners_logged(case, monkeypatch):
    client = MagicMock()
    client.get_experiment_by_name.return_value = None
    client.create_run.return_value.info.run_id = "best"
    monkeypatch.setattr(artifacts, "_client", lambda root: client)
    case["selection"].scores = [
        dict(task="classification", model="logistic", params={"model__C": 1.0}),
        dict(task="regression", model="ridge", params={"model__alpha": 0.1}),
        dict(task="regression", model="random_forest", params={"model__max_depth": 7}),
    ]
    artifacts.save_run(**case, tracking=True)
    params = {call.args[1]: call.args[2] for call in client.log_param.call_args_list}
    assert params["classification.C"] == "1.0"
    assert params["regression.alpha"] == "0.1"
    assert "regression.max_depth" not in params


def test_cpu_distribution_records_xgboost_version(monkeypatch):
    def cpu_only(package):
        if package == "xgboost-cpu":
            return "3.5.0"
        raise artifacts.PackageNotFoundError(package)

    monkeypatch.setattr(artifacts, "version", cpu_only)
    assert artifacts._versions()["xgboost"] == "3.5.0"
