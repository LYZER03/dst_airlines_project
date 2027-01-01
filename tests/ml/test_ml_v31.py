import json
from unittest.mock import MagicMock
import sys

import joblib
import numpy as np
import pandas as pd
import pytest

from ml.v31 import train_model, search, diagnostics


@pytest.fixture
def frame():
    records = []
    for month, days in [(7, 12), (8, 2), (12, 2)]:
        for day in range(1, days + 1):
            for i, delay in enumerate([-5, 0, 15, 16, 60, 61, 180, 181]):
                stamp = pd.Timestamp(year=2026, month=month, day=day, hour=3 + i, tz="UTC")
                records.append(
                    dict(
                        movement_id=len(records),
                        target_date=stamp.date(),
                        direction="arrival" if i % 2 else "departure",
                        departure_airport="AMS" if i % 2 else "CDG",
                        arrival_airport="CDG" if i % 2 else "MAD",
                        decision_utc=stamp - pd.Timedelta(hours=1),
                        scheduled_utc=stamp,
                        scheduled_hour_utc=stamp.hour,
                        scheduled_isodow_utc=stamp.isoweekday(),
                        scheduled_month_utc=month,
                        actual_utc=stamp + pd.Timedelta(minutes=delay),
                        silver_processed_at=pd.Timestamp("2027-01-01", tz="UTC"),
                        delay_minutes=delay,
                        is_delayed=int(delay > 15),
                        feature_version="2026.1-h60-rolling",
                        prior_route_flights=0,
                        prior_route_avg_delay_minutes=None,
                        prior_route_delay_rate=None,
                        aligned=True,
                    )
                )
    return pd.DataFrame(records)


def test_purge_at_fold_boundary(frame):
    i = 23
    stamp = frame.loc[24, "decision_utc"].normalize()
    frame.loc[i, "actual_utc"] = stamp
    frame.loc[i, "delay_minutes"] = (stamp - frame.loc[i, "scheduled_utc"]).total_seconds() / 60
    train, valid, folds, report = search.prepare(frame)
    assert len(folds) == 3
    assert i not in folds[0][0][0].index and i in folds[1][0][0].index
    for (a, b), window in zip(folds, report["folds"], strict=True):
        assert frame.loc[a[0].index, "actual_utc"].max() < pd.Timestamp(window["start"])
        assert frame.loc[b[0].index, "actual_utc"].max() < pd.Timestamp(window["end"])
        assert frame.loc[b[0].index, "decision_utc"].min() >= pd.Timestamp(window["start"])
        assert set(b[0].index).isdisjoint(valid[0].index)
    assert len(train[0]) == 96 and len(valid[0]) == 16


def test_threshold_and_cycles():
    y = np.array([0, 0, 1, 1])
    p = np.array([0.05, 0.12, 0.31, 0.4])
    threshold = diagnostics.threshold_for_f1(y, p)
    assert threshold == 0.31
    assert diagnostics.classification(y, p, threshold)["confusion_matrix"] == [[2, 0], [0, 2]]
    assert np.allclose(search.cycles(pd.DataFrame([[0, 1], [24, 8]])), [[0, 1, 0, 1]] * 2)


def test_diagnostic_only(monkeypatch, frame, tmp_path):
    monkeypatch.setattr(train_model, "ROOT", tmp_path)
    monkeypatch.setattr(train_model, "extract", lambda: frame)
    assert train_model.run([])["status"] == "DIAGNOSTIC"
    for flag in ("--final", "--mlflow"):
        with pytest.raises(SystemExit):
            train_model.run([flag])
    assert not list(tmp_path.iterdir())


def test_validation_and_tracking(monkeypatch, tmp_path, frame):
    monkeypatch.setattr(train_model, "ROOT", tmp_path)
    monkeypatch.setattr(train_model, "extract", lambda: frame)
    tracking = MagicMock()
    monkeypatch.setitem(sys.modules, "mlflow.tracking", tracking)
    client = tracking.MlflowClient.return_value
    client.get_experiment_by_name.return_value = None
    client.create_run.return_value.info.run_id = "trial"
    result = train_model.run(["--train", "--mlflow"])
    assert result["mlflow_run_id"] == "trial"
    client.set_terminated.assert_called_once_with("trial", status="FINISHED")
    directory = tmp_path / result["archive"]
    report = json.loads((directory / "report.json").read_text())
    assert "test" not in report and len(report["cv"]["classification"]) == 5
    assert len(report["cv"]["regression"]) == 6
    assert sum(b["n"] for b in report["diagnostics"]["delay_bands"].values()) == 16
    assert sum(b["n"] for b in report["diagnostics"]["calibration"]) == 16
    assert set(report["diagnostics"]["direction"]) == {"arrival", "departure"}
    for task, winner in report["winners"].items():
        scores = report["validation"][task]
        assert search.score(task, scores[winner]) >= search.score(task, scores["dummy"])
        model = joblib.load(directory / (task + ".joblib"))
        used = [c for _, _, cols in model.named_steps["prep"].transformers for c in cols]
        assert used == list(search.FEATURES[:-1])
        x = search.prepare(frame)[1][0]
        assert np.allclose(model.predict(x), model.predict(x.assign(scheduled_month_utc=1)))


def test_holdout_changes_cannot_reach_selection(frame):
    train, validation, folds, _ = search.prepare(frame)
    changed = frame.copy()
    mask = changed["scheduled_month_utc"] == 12
    changed.loc[mask, "departure_airport"] = "XYZ"
    changed.loc[mask, "delay_minutes"] = 500
    changed.loc[mask, "actual_utc"] = changed.loc[mask, "scheduled_utc"] + pd.Timedelta(minutes=500)
    changed.loc[mask, "is_delayed"] = 1
    other_train, other_validation, other_folds, _ = search.prepare(changed)
    for left, right in zip(
        [train, validation, *[v for pair in folds for v in pair]],
        [other_train, other_validation, *[v for pair in other_folds for v in pair]],
        strict=True,
    ):
        assert all(a.equals(b) for a, b in zip(left, right, strict=True))


def test_single_class_fold_refused(frame):
    mask = frame["scheduled_month_utc"] == 7
    frame.loc[mask, "delay_minutes"] = 0
    frame.loc[mask, "actual_utc"] = frame.loc[mask, "scheduled_utc"]
    frame.loc[mask, "is_delayed"] = 0
    with pytest.raises(ValueError, match="Both classes"):
        search.prepare(frame)
