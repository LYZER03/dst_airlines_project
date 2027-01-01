"""Archives V3 et V3.1 sur dossiers temporaires, sans serveur MLflow."""

import sys
from unittest.mock import MagicMock

import pytest

from ml.v3 import artifacts
from ml.v3 import train_model as v3
from ml.v31 import train_model as v31


def test_incomplete_archive_is_not_published(tmp_path, monkeypatch):
    previous = tmp_path / "previous"
    previous.mkdir()
    dump = MagicMock(side_effect=OSError("disk full"))
    monkeypatch.setattr(artifacts.joblib, "dump", dump)
    with pytest.raises(OSError, match="disk full"):
        artifacts.save_archive(tmp_path, {}, {"classification": object()})
    assert list(tmp_path.iterdir()) == [previous]


@pytest.mark.parametrize("version", [v3, v31])
def test_tracking_failure_keeps_local_report(tmp_path, monkeypatch, version):
    root = tmp_path / version.ROOT.name
    monkeypatch.setattr(version, "ROOT", root)
    tracking = MagicMock()
    monkeypatch.setitem(sys.modules, "mlflow.tracking", tracking)
    client = tracking.MlflowClient.return_value
    client.get_experiment_by_name.return_value = None
    client.create_run.return_value.info.run_id = "trial"
    client.log_artifacts.side_effect = OSError("upload failed")
    report = dict(
        version="2026.1-h60-rolling",
        mode="retrospective",
        validation_start="2026-08-01",
        test_start="2026-12-01",
        horizon_minutes=60,
        winners={"regression": "ridge"},
        validation={"regression": {"ridge": {"mae": 4}}},
    )
    if version is v3:
        report["test"] = {"regression": {"mae": 5}}
    else:
        report.update(
            v3_reference={"regression": {"mae": 6}},
            diagnostics={"optimized": dict(threshold=0.4, precision=0.3, recall=0.5, f1=0.375)},
            duration_seconds=10,
        )
    archive = artifacts.save_archive(root, report, {})
    with pytest.raises(OSError, match="upload failed"):
        if version is v3:
            v3.track(root, archive, report)
        else:
            v31.track(archive, report)
    tracking.MlflowClient.assert_called_once_with(
        tracking_uri="sqlite:///" + (root / "tracking.db").as_posix()
    )
    client.create_experiment.assert_called_once_with(
        version.EXPERIMENT, artifact_location=(root / "mlruns").as_uri()
    )
    client.set_terminated.assert_called_once_with("trial", status="FAILED")
    assert (archive / "report.json").is_file()
    metrics = {call.args[1] for call in client.log_metric.call_args_list}
    assert "validation_regression_ridge_mae" in metrics
    assert ("test_regression_mae" in metrics) == (version is v3)
    assert ("reference_regression_mae" in metrics) == (version is v31)
    assert ("validation_optimized_threshold" in metrics) == (version is v31)
