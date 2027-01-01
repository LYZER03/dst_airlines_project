import json
from unittest.mock import patch

import joblib
import numpy as np
import pandas as pd
import pytest

from ml.v1.features import historical_rate, map_columns, split_periods
from ml.train_model import main, prepare_demo, run_demo


@pytest.fixture
def flights():
    n = 240
    rows = np.arange(n)
    dates = pd.date_range("2025-08-01", periods=180, freq="4h", tz="UTC").append(
        pd.date_range("2025-09-01", periods=60, freq="6h", tz="UTC")
    )
    return pd.DataFrame(
        {
            "arrival_ts": dates,
            "arrival_hour": dates.hour,
            "month": dates.month,
            "day_of_week": dates.day_of_week,
            "is_weekend": dates.day_of_week >= 5,
            "visibility_m": np.where(rows % 5 == 0, 300, 9000),
            "wind_gusts_kmh": rows % 83,
            "hourly_flight_count": rows % 60,
            "origin_airport": np.where(rows % 2, "LHR", "MAD"),
            "icao24": rows % 7,
            "delay_minutes": rows % 31,
        }
    )


def test_holdout_cannot_change_training(flights):
    train, _, _ = prepare_demo(flights)
    flights.loc[180:, ["hourly_flight_count", "delay_minutes", "visibility_m"]] = 99999
    changed, _, _ = prepare_demo(flights.iloc[:-10])
    pd.testing.assert_frame_equal(train, changed)


def test_same_instant_and_expired_flights_excluded():
    data = pd.DataFrame(
        {
            "ts": pd.to_datetime(["2025-01-01", "2025-01-01", "2025-01-08", "2025-01-09"]),
            "route": ["A"] * 4,
        }
    )
    rates = historical_rate(data, "ts", "route", 7, pd.Series([1, 0, 1, 0]))
    assert rates.tolist() == [0, 0, 0.5, 1]


def test_test_labels_never_update_history(flights):
    train, test, _ = prepare_demo(flights)
    assert (test.iloc[-15:]["aircraft_delay_rate_7d"] == 0).all()
    assert train.arrival_ts.max() < test.arrival_ts.min()


def test_no_cross_year_mix(flights):
    extra = flights.iloc[:1].copy()
    extra["arrival_ts"] += pd.DateOffset(years=1)
    train, test = split_periods(pd.concat([flights, extra]), map_columns(flights))
    assert len(train) + len(test) == len(flights)


def test_explicit_demo_required():
    with patch("sys.argv", ["train_model"]), patch("ml.train_model.load_data") as read:
        with pytest.raises(SystemExit) as exc:
            main()
        assert exc.value.code == 2
        read.assert_not_called()


def test_end_to_end_demo(flights, tmp_path):
    report = run_demo(flights, tmp_path, iterations=1)
    assert report["target_source"] == "demo"
    assert report["train_size"] == 180 and report["test_size"] == 60
    models = tmp_path / "models"
    meta = json.loads((models / "model_meta.json").read_text())
    assert meta["target_source"] == "demo"
    assert {"is_delayed_sim", "delay_minutes", "delay_minutes_ml"}.isdisjoint(meta["all_features"])
    for model in ["xgb_classifier.pkl", "xgb_regressor.pkl"]:
        pipeline = joblib.load(models / model)
        assert list(pipeline.feature_names_in_) == meta["all_features"]
        assert len(pipeline.predict(pd.DataFrame([meta["defaults"]]))) == 1
