"""Tests de coordination sans serveur, ajustement réel ni écriture de modèle."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from ml.v2 import train_model as driver

ARGS = [
    "--horizon-minutes",
    "60",
    "--validation-start",
    "2026-07-10T02:00:00+02:00",
    "--test-start",
    "2026-12-19T00:00:00Z",
]


@pytest.fixture
def mocks(monkeypatch):
    names = (
        "_connect_test",
        "extract_dataset",
        "diagnose",
        "split_dataset",
        "explore",
        "tune_and_select",
        "explain_validation",
        "evaluate_final",
        "save_run",
    )
    calls = {name: MagicMock() for name in names}
    for name, mock in calls.items():
        monkeypatch.setattr(driver, name, mock)
    calls["diagnose"].return_value = {"ready": True}
    calls["split_dataset"].return_value = SimpleNamespace(
        train=SimpleNamespace(X=[1, 2]),
        validation=SimpleNamespace(X=[3]),
        excluded_train=1,
        excluded_validation=0,
    )
    calls["explore"].return_value = {"overview": {"flights": 2}}
    calls["tune_and_select"].return_value = SimpleNamespace(
        classifier_name="logistic", regressor_name="ridge", scores=[]
    )
    calls["explain_validation"].return_value = {}
    calls["evaluate_final"].return_value = {"metrics": {"overall": {"support": 1}}}
    calls["save_run"].return_value = {"archive": "local", "mlflow_run_id": None}
    return calls


def test_offline_plan(mocks):
    report = driver.run(ARGS)
    assert report["mode"] == "plan"
    assert report["configuration"]["validation_start"] == "2026-07-10T00:00:00+00:00"
    for mock in mocks.values():
        mock.assert_not_called()


@pytest.mark.parametrize(
    "extra",
    [
        ["--fixed-pair", "--without-xgboost"],
        ["--final"],
        ["--train", "--final"],
        ["--train", "--mlflow"],
        ["--validation-start", "2026-12-20T00:00:00Z"],
        ["--test-start", "2026-12-19"],
        ["--simulated-lag-minutes", "-1"],
        ["--folds", "1"],
    ],
)
def test_invalid_options(mocks, extra):
    with pytest.raises(SystemExit) as exc:
        driver.run(ARGS + extra)
    assert exc.value.code == 2
    mocks["_connect_test"].assert_not_called()


def test_validation_only(mocks):
    report = driver.run(ARGS + ["--train", "--without-xgboost"])
    assert report["mode"] == "validation"
    assert "test_metrics" not in report
    assert mocks["extract_dataset"].call_args.kwargs["allow_simulated_history"] is False
    assert mocks["tune_and_select"].call_args.kwargs["include_xgboost"] is False
    mocks["_connect_test"].return_value.close.assert_called_once()
    mocks["evaluate_final"].assert_not_called()
    mocks["save_run"].assert_not_called()


def test_fixed_validation_only(mocks):
    report = driver.run(ARGS + ["--train", "--fixed-pair"])
    assert report["configuration"]["fixed_pair"]
    assert report["configuration"]["iterations"] == 0
    assert mocks["tune_and_select"].call_args.kwargs["fixed_pair"]
    mocks["evaluate_final"].assert_not_called()
    mocks["save_run"].assert_not_called()


def test_final_with_explicit_simulation(mocks, tmp_path):
    report = driver.run(
        ARGS
        + ["--train", "--final", "--output-dir", str(tmp_path), "--simulated-lag-minutes", "30"]
    )
    assert report["mode"] == "final"
    assert mocks["extract_dataset"].call_args.kwargs["allow_simulated_history"] is True
    for name in ("split_dataset", "explore", "tune_and_select"):
        assert mocks[name].call_args.kwargs["simulated_lag_minutes"] == 30
    mocks["evaluate_final"].assert_called_once()
    mocks["save_run"].assert_called_once()
    assert mocks["save_run"].call_args.kwargs["tracking"] is False


def test_extraction_failure_closes_connection(mocks):
    mocks["extract_dataset"].side_effect = ValueError("Jeu vide")
    assert driver.main(ARGS + ["--train"]) == 1
    mocks["_connect_test"].return_value.close.assert_called_once()
    mocks["tune_and_select"].assert_not_called()
    mocks["save_run"].assert_not_called()


def test_diagnostic_without_training(mocks):
    report = driver.run(ARGS + ["--diagnose"])
    assert report["mode"] == "diagnostic"
    mocks["diagnose"].assert_called_once()
    mocks["tune_and_select"].assert_not_called()
    mocks["save_run"].assert_not_called()


def test_failed_diagnostic_blocks_training(mocks):
    mocks["diagnose"].return_value = {"ready": False, "reason": "train vide"}
    assert driver.main(ARGS + ["--train"]) == 1
    mocks["tune_and_select"].assert_not_called()
    mocks["evaluate_final"].assert_not_called()


def test_final_archive_matches_report_and_split(mocks, tmp_path):
    report = driver.run(ARGS + ["--train", "--final", "--mlflow", "--output-dir", str(tmp_path)])
    diagnostic = mocks["diagnose"].call_args.kwargs
    for key in ("validation_start", "test_start", "simulated_lag_minutes"):
        assert mocks["split_dataset"].call_args.kwargs[key] == diagnostic[key]
    save = mocks["save_run"].call_args
    assert save.kwargs["tracking"] is True
    evaluation = save.args[2]
    for key in ("configuration", "checks", "eda_train"):
        assert evaluation[key] == report[key]
    assert evaluation["metrics"] == report["test_metrics"]
