"""Découpage et transformations sur données synthétiques uniquement."""

import numpy as np
import pandas as pd
import pytest

from ml.v2.diagnostics import diagnose
from ml.v2.extract import Dataset
from ml.v2.preprocessing import build_preprocessor, split_dataset
from pipelines.batch.gold.features import MODEL_COLUMNS

START = pd.Timestamp("2026-07-01T00:00:00Z")
DAY = pd.Timedelta(days=1)
CUTS = {"validation_start": START + 2 * DAY, "test_start": START + 4 * DAY}


def sample():
    times = pd.DatetimeIndex([START + i * DAY for i in (0, 1, 2, 2, 3, 4, 5)])
    meta = pd.DataFrame(
        {
            "movement_id": range(7),
            "decision_utc": times,
            "actual_utc": times + pd.Timedelta(hours=1),
            "label_available_utc": times + DAY,
            "feature_version": "2026.1-h60-rolling",
        }
    )
    x = pd.DataFrame(
        {
            "direction": "arrival",
            "departure_airport": ["FIH", None, "MAD", None, "MAD", "NCE", "NCE"],
            "arrival_airport": "CDG",
            "scheduled_hour_utc": 1,
            "scheduled_isodow_utc": times.isocalendar().day.to_numpy(dtype=int),
            "scheduled_month_utc": 7,
            "prior_route_flights": range(7),
            "prior_route_avg_delay_minutes": np.nan,
            "prior_route_delay_rate": np.nan,
        },
        columns=MODEL_COLUMNS,
    )
    minutes = pd.Series([-1, 15, 16, 20, 0, 40, 2])
    return Dataset(x, (minutes > 15).astype(int), minutes, meta)


def test_cyclic_without_month_across_calendar():
    x = sample().X
    full = build_preprocessor(cyclic=True).fit(x)
    prep = build_preprocessor(cyclic=True, include_month=False).fit(x)
    names = full.get_feature_names_out()
    expected = full.transform(x)[:, names != "numeric__scheduled_month_utc"]
    assert expected.shape[1] == len(names) - 1
    assert tuple(prep.feature_names_in_) == MODEL_COLUMNS
    for month in range(1, 13):
        np.testing.assert_allclose(prep.transform(x.assign(scheduled_month_utc=month)), expected)


def test_boundaries_and_delayed_labels():
    parts = split_dataset(sample(), **CUTS)
    assert parts.train.X.index.tolist() == [0]
    assert parts.validation.X.index.tolist() == [2, 3]
    assert parts.test.X.index.tolist() == [5, 6]
    assert parts.excluded_train == parts.excluded_validation == 1
    assert parts.validation.y_minutes.tolist() == [16, 20]


def test_simulation_explicit_only():
    data = sample()
    data.metadata["feature_version"] = "2026.1-h60-rolling-simlag30"
    with pytest.raises(ValueError, match="explicite"):
        split_dataset(data, **CUTS)
    parts = split_dataset(data, **CUTS, simulated_lag_minutes=30)
    assert parts.excluded_train == parts.excluded_validation == 0


def test_reject_empty_training_after_backfill():
    data = sample()
    data.metadata["label_available_utc"] = START + 30 * DAY
    with pytest.raises(ValueError, match="Entraînement"):
        split_dataset(data, **CUTS)


def test_invalid_cutoffs():
    with pytest.raises(ValueError, match="fuseau"):
        split_dataset(sample(), validation_start="2026-07-01", test_start=START)
    with pytest.raises(ValueError, match="avant"):
        split_dataset(sample(), validation_start=START, test_start=START)


def test_no_target_or_duplicate_id():
    data = sample()
    data.X["is_delayed"] = data.y_class
    with pytest.raises(ValueError, match="Colonnes"):
        split_dataset(data, **CUTS)
    data = sample()
    data.metadata.loc[6, "movement_id"] = 0
    with pytest.raises(ValueError, match="dupliqué"):
        split_dataset(data, **CUTS)


def test_transform_unknown_airports_and_empty_history():
    parts = split_dataset(sample(), **CUTS)
    prep = build_preprocessor()
    train = prep.fit_transform(parts.train.X)
    names = prep.get_feature_names_out()
    assert any("FIH" in name for name in names)
    assert not any("MAD" in name or "NCE" in name for name in names)
    for subset in (parts.validation, parts.test):
        values = prep.transform(subset.X)
        assert values.shape[1] == train.shape[1]
        assert np.isfinite(values).all()


def test_already_occurred_in_all_periods():
    data = sample()
    data.metadata["label_available_utc"] = data.metadata["actual_utc"]
    for i in (0, 2, 5):
        data.metadata.loc[i, "actual_utc"] = data.metadata.loc[i, "decision_utc"]
    split = split_dataset(data, **CUTS)
    assert split.train.X.index.tolist() == [1]
    assert split.validation.X.index.tolist() == [3, 4]
    assert split.test.X.index.tolist() == [6]
    checks = diagnose(data, **CUTS, n_splits=3)
    assert checks["train"]["already_occurred"] == 1
    assert checks["validation"]["already_occurred"] == 1
    assert checks["test_already_occurred"] == 1
    assert not checks["ready"]


def test_diagnose_backfill_and_fold_budget():
    data = sample()
    data.metadata["label_available_utc"] = START + 30 * DAY
    checks = diagnose(data, **CUTS, n_splits=3)
    assert checks["train"]["labels_unavailable"] == 2
    assert not checks["ready"]
    data.metadata["label_available_utc"] = data.metadata["actual_utc"]
    checks = diagnose(data, **CUTS, n_splits=3)
    assert "insuffisantes" in checks["reason"]
