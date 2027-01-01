"""Tests synthétiques du périmètre temporel et des indicateurs EDA."""

import pandas as pd
import pytest

from ml.v2.eda import explore, training_mask
from ml.v2.extract import Dataset

CUTOFF = pd.Timestamp("2026-07-05T00:00:00Z")


def sample():
    times = pd.to_datetime(["2026-07-01", "2026-07-03", "2026-07-04", "2026-07-05"], utc=True)
    metadata = pd.DataFrame(
        {
            "decision_utc": times,
            "target_date": times.date,
            "actual_utc": times + pd.Timedelta(hours=2),
            "label_available_utc": times + pd.Timedelta(days=1),
            "feature_version": "2026.1-h60-rolling",
        }
    )
    x = pd.DataFrame(
        {
            "direction": ["arrival", "departure", "arrival", "departure"],
            "departure_airport": ["FIH", "CDG", "MAD", "CDG"],
            "arrival_airport": ["CDG", "MAD", "CDG", "FIH"],
            "scheduled_hour_utc": [1, 1, 1, 1],
            "prior_route_flights": [0, 3, 5, 6],
            "prior_route_avg_delay_minutes": [None, 4, 8, 10],
        }
    )
    return Dataset(x, pd.Series([0, 1, 1, 1]), pd.Series([-1, 16, 300, 600]), metadata)


def test_cutoff_and_observed_days():
    data = sample()
    assert training_mask(data, cutoff_utc=CUTOFF).tolist() == [True, True, False, False]
    result = explore(data, cutoff_utc=CUTOFF)
    summary = result["overview"]
    assert summary["flights"] == summary["observed_days"] == 2
    assert summary["unobserved_days_in_span"] == 1
    assert summary["history_coverage"] == summary["delay_rate"] == 0.5
    assert result["distribution"]["min"] == -1
    assert result["distribution"]["max"] == 16
    assert result["variables"].loc["prior_route_avg_delay_minutes", "missing"] == 1
    assert result["by_direction"]["delayed"].tolist() == [0, 1]
    assert len(result["by_route"]) == 2
    assert "late" not in data.X


def test_late_backfill_does_not_enable_simulation():
    data = sample()
    data.metadata["label_available_utc"] = CUTOFF
    with pytest.raises(ValueError, match="Aucune cible"):
        explore(data, cutoff_utc=CUTOFF)
    with pytest.raises(ValueError, match="incompatible"):
        explore(data, cutoff_utc=CUTOFF, simulated_lag_minutes=30)


def test_simulation_matches_gold():
    data = sample()
    data.metadata["feature_version"] = "2026.1-h60-rolling-simlag30"
    with pytest.raises(ValueError, match="explicite"):
        explore(data, cutoff_utc=CUTOFF)
    result = explore(data, cutoff_utc=CUTOFF, simulated_lag_minutes=30)
    assert result["overview"]["flights"] == 3


def test_invalid_cutoff_and_alignment():
    data = sample()
    with pytest.raises(ValueError, match="fuseau"):
        explore(data, cutoff_utc="2026-07-05")
    data.X.index = [1, 2, 3, 4]
    with pytest.raises(ValueError, match="alignés"):
        explore(data, cutoff_utc=CUTOFF)
