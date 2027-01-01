import os
import subprocess
from unittest.mock import patch

import pytest

from infra.airflow.runners.ml_runner import run

RUN = "manual__ml_test"


@pytest.fixture
def worker(tmp_path):
    env = {
        "DST_PROJECT_ROOT": str(tmp_path / "project"),
        "DST_ENV": "test",
        "DST_ML_MODE": "diagnose",
        "DST_GOLD_TEST_PORT": "5433",
        "DST_GOLD_HORIZON_MINUTES": "60",
        "DST_ML_VALIDATION_START": "2026-07-14T01:00+02:00",
        "DST_ML_TEST_START": "2026-12-19T00:00Z",
    }
    with patch.dict(os.environ, env, clear=True), patch("subprocess.run") as call:
        yield call


def test_simulate():
    with patch.dict(os.environ, {}, clear=True), patch("subprocess.run") as call:
        run(RUN, 1)
        call.assert_not_called()


def test_diagnostic(worker):
    run(RUN, 1)
    args = worker.call_args.args[0]
    assert "2026-07-13T23:00:00+00:00" in args
    assert "--diagnose" in args and "--train" not in args
    assert "--final" not in args and "--mlflow" not in args
    assert "--simulated-lag-minutes" not in args
    assert "--fixed-pair" not in args


@pytest.mark.parametrize("mode", ["diagnose", "train", "final"])
def test_fixed_pair(worker, tmp_path, mode):
    os.environ.update(DST_ML_MODE=mode, DST_ML_FIXED_PAIR="1")
    if mode == "final":
        os.environ.update(DST_ML_FINAL_RUN_ID=RUN, DST_ML_OUTPUT_DIR=str(tmp_path / "models"))
    run(RUN, 1)
    worker.assert_called_once()
    args = worker.call_args.args[0]
    assert args.count("--fixed-pair") == 1
    assert "--without-xgboost" not in args
    assert "--simulated-lag-minutes" not in args
    assert ("--train" in args) == (mode != "diagnose")
    assert ("--diagnose" in args) == (mode == "diagnose")
    assert ("--final" in args) == (mode == "final")
    assert ("--mlflow" in args) == (mode == "final")


def test_fixed_pair_simulation(worker):
    os.environ.update(DST_ML_MODE="simulate", DST_ML_FIXED_PAIR="1")
    run(RUN, 1)
    worker.assert_not_called()


def test_fixed_pair_requires_xgboost(worker):
    os.environ.update(DST_ML_FIXED_PAIR="1", DST_ML_XGBOOST="0")
    with pytest.raises(ValueError, match="XGBoost"):
        run(RUN, 1)
    worker.assert_not_called()


def test_fixed_pair_final_requires_confirmation(worker, tmp_path):
    os.environ.update(
        DST_ML_FIXED_PAIR="1", DST_ML_MODE="final", DST_ML_OUTPUT_DIR=str(tmp_path / "models")
    )
    with pytest.raises(ValueError, match="non confirm"):
        run(RUN, 1)
    worker.assert_not_called()


def test_train(worker):
    os.environ.update(DST_ML_MODE="train", DST_ML_XGBOOST="0", MLFLOW_TRACKING_URI="ignored")
    run(RUN, 1)
    args = worker.call_args.args[0]
    assert "--train" in args and "--without-xgboost" in args
    assert "--final" not in args and "--output-dir" not in args and "--mlflow" not in args
    assert "MLFLOW_TRACKING_URI" not in worker.call_args.kwargs["env"]


@pytest.mark.parametrize(
    "key,value",
    [
        ("DST_ML_MODE", "execute"),
        ("DST_ENV", "production"),
        ("DST_PRODUCTION_ENABLED", "1"),
        ("DST_ML_VALIDATION_START", "2026-07-14T00:00"),
        ("DST_ML_TEST_START", "2026-07-13T22:00Z"),
        ("DST_GOLD_HORIZON_MINUTES", "-1"),
        ("DST_GOLD_TEST_PORT", "65536"),
        ("DST_ML_FOLDS", "1"),
        ("DST_ML_ITERATIONS", "0"),
        ("DST_ML_XGBOOST", "yes"),
        ("DST_ML_FIXED_PAIR", "yes"),
    ],
)
def test_invalid_config(worker, key, value):
    os.environ[key] = value
    with pytest.raises(ValueError):
        run(RUN, 1)
    worker.assert_not_called()


def test_final_guard(worker, tmp_path):
    os.environ.update(DST_ML_MODE="final", DST_ML_OUTPUT_DIR=str(tmp_path / "models"))
    with pytest.raises(ValueError):
        run(RUN, 1)
    os.environ["DST_ML_FINAL_RUN_ID"] = RUN
    for uid, attempt in [("other", 1), (RUN, 2)]:
        with pytest.raises(ValueError):
            run(uid, attempt)
    os.environ["DST_ML_OUTPUT_DIR"] = os.environ["DST_PROJECT_ROOT"]
    with pytest.raises(ValueError):
        run(RUN, 1)
    worker.assert_not_called()


def test_final_tracking(worker, tmp_path):
    output = tmp_path / "models"
    os.environ.update(DST_ML_MODE="final", DST_ML_OUTPUT_DIR=str(output), DST_ML_FINAL_RUN_ID=RUN)
    run(RUN, 1)
    args = worker.call_args.args[0]
    assert "--train" in args
    assert args[-4:] == ["--final", "--output-dir", str(output.resolve()), "--mlflow"]
    assert worker.call_args.kwargs["check"] is True


def test_failure(worker):
    worker.side_effect = subprocess.CalledProcessError(1, ["python"])
    with pytest.raises(subprocess.CalledProcessError):
        run(RUN, 1)
    worker.assert_called_once()
