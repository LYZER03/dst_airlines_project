"""Extraction ML 2026 sur données synthétiques, sans serveur."""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pandas as pd
import pytest
from psycopg2.extensions import TRANSACTION_STATUS_IDLE

from ml.v2.extract import extract_dataset, prepare_dataset
from pipelines.batch.gold.features import MODEL_COLUMNS


def flight(uid, delay):
    planned = datetime(2026, 12, 21, 6 + uid, tzinfo=UTC)
    return {
        "movement_id": uid,
        "target_date": planned.date(),
        "direction": "arrival",
        "departure_airport": "FIH",
        "arrival_airport": "CDG",
        "scheduled_utc": planned,
        "scheduled_hour_utc": planned.hour,
        "scheduled_isodow_utc": planned.isoweekday(),
        "scheduled_month_utc": planned.month,
        "decision_utc": planned - timedelta(hours=1),
        "actual_utc": planned + timedelta(minutes=delay),
        "silver_processed_at": planned + timedelta(days=1),
        "prior_route_flights": 0,
        "prior_route_avg_delay_minutes": None,
        "prior_route_delay_rate": None,
        "feature_version": "2026.1-h60-rolling",
        "delay_minutes": delay,
        "is_delayed": int(delay > 15),
        "aligned": True,
    }


def test_columns_and_order():
    frame = pd.DataFrame([flight(3, 83), flight(1, -1), flight(2, 15)])
    result = prepare_dataset(frame, horizon_minutes=60)
    assert tuple(result.X.columns) == MODEL_COLUMNS
    assert result.metadata["movement_id"].tolist() == [1, 2, 3]
    assert result.y_class.tolist() == [0, 0, 1]
    assert result.y_minutes.tolist() == [-1, 15, 83]
    assert result.X["prior_route_delay_rate"].isna().all()
    assert result.metadata["label_available_utc"].equals(result.metadata["silver_processed_at"])
    forbidden = {"movement_id", "actual_utc", "delay_minutes", "is_delayed", "silver_processed_at"}
    assert forbidden.isdisjoint(result.X.columns)


@pytest.mark.parametrize(
    "change",
    [
        {"movement_id": 1},
        {"feature_version": "2026.1-h30-rolling"},
        {"aligned": None},
        {"delay_minutes": 16},
        {"is_delayed": 1},
        {"decision_utc": None},
        {"decision_utc": datetime(2026, 12, 21, 5, tzinfo=UTC)},
    ],
)
def test_inconsistent_rows(change):
    frame = pd.DataFrame([flight(1, 83), {**flight(2, 15), **change}])
    with pytest.raises(ValueError):
        prepare_dataset(frame, horizon_minutes=60)


def test_simulation_requires_opt_in():
    frame = pd.DataFrame([flight(1, 83)])
    frame["feature_version"] = "2026.1-h60-rolling-simlag30"
    with pytest.raises(ValueError, match="simulé"):
        prepare_dataset(frame, horizon_minutes=60)
    result = prepare_dataset(frame, horizon_minutes=60, allow_simulated_history=True)
    assert result.y_class.tolist() == [1]


def test_refuse_production():
    conn = MagicMock(closed=0, autocommit=False)
    conn.info.dbname = "dst_db"
    with pytest.raises(ValueError):
        extract_dataset(conn, horizon_minutes=60)
    conn.cursor.assert_not_called()


def test_read_only_before_query():
    conn = MagicMock(closed=0, autocommit=False)
    conn.info.dbname = "dst_gold_test"
    conn.get_transaction_status.return_value = TRANSACTION_STATUS_IDLE
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = ("dst_gold_test",)
    record = flight(1, 83)
    cursor.description = [MagicMock() for _ in record]
    for col, field in zip(cursor.description, record, strict=True):
        col.name = field
    cursor.fetchall.return_value = [tuple(record.values())]
    assert extract_dataset(conn, horizon_minutes=60).y_minutes.tolist() == [83]
    assert cursor.execute.call_args_list[0].args == ("SET TRANSACTION READ ONLY",)
