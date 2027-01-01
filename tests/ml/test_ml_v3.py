from unittest.mock import MagicMock

import joblib
import pandas as pd
import pytest

from ml.v3 import extract, train_model


def flight(uid, date, delay):
    planned = pd.Timestamp(date, tz="UTC")
    return dict(
        movement_id=uid,
        target_date=planned.date(),
        scheduled_utc=planned,
        decision_utc=planned - pd.Timedelta(hours=1),
        actual_utc=planned + pd.Timedelta(minutes=delay),
        silver_processed_at=pd.Timestamp("2027-01-01", tz="UTC"),
        direction="arrival",
        departure_airport="AMS" if planned.month == 7 else "MAD",
        arrival_airport="CDG",
        scheduled_hour_utc=planned.hour,
        scheduled_isodow_utc=planned.isoweekday(),
        scheduled_month_utc=planned.month,
        delay_minutes=delay,
        is_delayed=int(delay > 15),
        feature_version=extract.VERSION,
        aligned=True,
        prior_route_flights=0,
        prior_route_delay_rate=None,
        prior_route_avg_delay_minutes=None,
    )


@pytest.fixture
def frame():
    return pd.DataFrame(
        [
            flight(m * 100 + i, f"2026-{m:02d}-10 12:00", i % 2 * 20)
            for m in (7, 8, 12)
            for i in range(12)
        ]
    )


def test_cutoffs_and_inputs(frame):
    extra = pd.DataFrame(
        [
            flight(1, "2026-07-31 23:50", 10),
            flight(2, "2026-11-30 23:58", 20),
            flight(3, "2026-07-05 13:00", -60),
            flight(4, "2026-08-01 01:00", 2),
        ]
    )
    parts, r = extract.split(pd.concat([frame, extra], ignore_index=True))
    assert r["counts"] == {"train": 12, "validation": 13, "test": 12}
    assert r["already_observed"] == 1 and r["excluded_at_cutoff"] == 2
    for x, _, _ in parts.values():
        assert tuple(x.columns) == extract.FEATURES
        assert len(x.columns) == 6 and not any("prior" in c for c in x)


@pytest.mark.parametrize(
    "column,value",
    [
        ("feature_version", "2026.1-h60-rolling-simlag60"),
        ("scheduled_hour_utc", 23),
        ("aligned", False),
        ("is_delayed", 1),
        ("movement_id", 700),
    ],
)
def test_bad_data(frame, column, value):
    frame[column] = value
    with pytest.raises(ValueError):
        extract.split(frame)


def test_db_guard(monkeypatch):
    for k in ("PGHOSTADDR", "PGPASSWORD", "PGSERVICE", "PGOPTIONS"):
        monkeypatch.delenv(k, raising=False)
    conn = MagicMock()
    monkeypatch.setattr(extract.psycopg2, "connect", lambda **kw: conn)
    cur = conn.cursor.return_value.__enter__.return_value
    cur.fetchone.return_value = ("dst_db", "dst_admin", "dst_admin", "on", 5432)
    with pytest.raises(ValueError):
        extract.extract()
    conn.set_session.assert_called_once_with(readonly=True)
    cur.fetchall.assert_not_called()


def test_defaults(frame, monkeypatch, tmp_path):
    monkeypatch.setattr(train_model, "extract", lambda: frame)
    monkeypatch.setattr(train_model, "ROOT", tmp_path)
    assert train_model.run([])["status"] == "DIAGNOSTIC"
    with pytest.raises(SystemExit):
        train_model.run(["--final"])
    assert not list(tmp_path.iterdir())


def test_ten_models_and_archive(frame, monkeypatch, tmp_path):
    monkeypatch.setattr(train_model, "extract", lambda: frame)
    monkeypatch.setattr(train_model, "ROOT", tmp_path)
    result = train_model.run(["--train"])
    assert "test" not in result
    assert len(result["validation"]) == 2
    for task, metrics in result["validation"].items():
        assert len(metrics) == 9
        assert result["winners"][task] in metrics
        loaded = joblib.load(tmp_path / result["archive"] / (task + ".joblib"))
        assert loaded.n_features_in_ == 6
    final = train_model.run(["--train", "--final"])
    assert final["winners"] == result["winners"]
    assert "mae" in final["test"]["regression"]
    assert "average_precision" in final["test"]["classification"]


def test_mlflow_local_only(monkeypatch, tmp_path):
    import sys

    tracker = MagicMock()
    monkeypatch.setitem(sys.modules, "mlflow.tracking", tracker)
    client = tracker.MlflowClient.return_value
    client.get_experiment_by_name.return_value = None
    client.create_run.return_value.info.run_id = "run-id"
    report = dict(
        version=extract.VERSION,
        mode="retrospective",
        horizon_minutes=60,
        validation_start="2026-08-01",
        test_start="2026-12-01",
        winners={"regression": "ridge"},
        validation={"regression": {"ridge": {"mae": 4.0}}},
    )
    assert train_model.track(tmp_path, tmp_path / "archive", report) == "run-id"
    client.log_metric.assert_called_once_with("run-id", "validation_regression_ridge_mae", 4.0)
    client.set_terminated.assert_called_once_with("run-id", status="FINISHED")
    client.get_experiment_by_name.return_value = MagicMock(artifact_location="https://invalid")
    with pytest.raises(ValueError):
        train_model.track(tmp_path, tmp_path / "archive", report)
    client.create_run.assert_called_once()
