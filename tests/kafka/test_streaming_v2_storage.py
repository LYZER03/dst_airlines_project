import os
from unittest.mock import patch

import pytest

from pipelines.streaming.v2 import storage
from pipelines.streaming.v2.contracts import ReplayEvent
from shared.api_v2 import PredictionOutput

ARCHIVE = "20261228T120000Z_" + "a" * 32


@pytest.fixture
def offline():
    env = {
        "DST_ENV": "test",
        "DST_STREAMING_WRITE_ENABLED": "1",
        "DST_STREAMING_ARCHIVE_ID": ARCHIVE,
        "DST_GOLD_TEST_PORT": "5433",
    }
    with (
        patch.dict(os.environ, env, clear=True),
        patch.object(storage.psycopg2, "connect") as connect,
    ):
        conn = connect.return_value
        conn.closed = 0
        conn.autocommit = False
        conn.info.dbname = "dst_gold_test"
        cursor = conn.cursor.return_value.__enter__.return_value
        yield connect, conn, cursor


@pytest.fixture
def sample():
    event = ReplayEvent.model_validate(
        {
            "schema_version": "2.0",
            "event_type": "cdg.historical.prediction",
            "movement_id": 42,
            "target_date": "2026-07-14",
            "feature_version": "2026.1-h60-rolling",
            "payload": {
                "direction": "arrival",
                "departure_airport": "AMS",
                "arrival_airport": "CDG",
                "scheduled_utc": "2026-07-14T10:00:00Z",
                "decision_utc": "2026-07-14T09:00:00Z",
                "prior_route_flights": 0,
                "prior_route_avg_delay_minutes": None,
                "prior_route_delay_rate": None,
            },
        }
    )
    result = PredictionOutput.model_validate(
        {
            "is_delayed_prediction": False,
            "delay_probability": 0.1,
            "predicted_delay_minutes": -2.0,
            "model": {
                "classifier": "logistic",
                "regressor": "ridge",
                "history_mode": "strict",
                "feature_version": event.feature_version,
                "horizon_minutes": 60,
            },
        }
    )
    return event, result


def test_insert_and_duplicate(offline, sample):
    connect, conn, cursor = offline
    with storage.open_store() as store:
        cursor.fetchone.side_effect = [(storage.DATABASE,), ("inserted",)]
        assert store.save(*sample) is True
        sql, values = cursor.execute.call_args.args
        assert "ON CONFLICT (event_key, archive_id) DO NOTHING" in sql
        assert values[:2] == (storage.encode(sample[0])[0].decode(), ARCHIVE)
        assert values[-3:] == (False, 0.1, -2.0)
        cursor.fetchone.side_effect = [(storage.DATABASE,), None, values]
        assert store.save(*sample) is False
        cursor.execute.assert_called_with(storage.LOOKUP, values[:2])
    assert connect.call_args.kwargs["hostaddr"] == "127.0.0.1"
    assert connect.call_args.kwargs["dbname"] == "dst_gold_test"
    assert conn.__exit__.call_count == 2
    conn.close.assert_called_once()


def test_divergence(offline, sample):
    _, conn, cursor = offline
    cursor.fetchone.side_effect = [(storage.DATABASE,), None, ("different",)]
    with storage.open_store() as store, pytest.raises(storage.PredictionConflict):
        store.save(*sample)
    assert conn.__exit__.call_args.args[0] is storage.PredictionConflict


def test_commit_failure(offline, sample):
    _, conn, cursor = offline
    cursor.fetchone.side_effect = [(storage.DATABASE,), ("inserted",)]
    conn.__exit__.side_effect = storage.psycopg2.OperationalError()
    with storage.open_store() as store, pytest.raises(storage.psycopg2.OperationalError):
        store.save(*sample)


def test_wrong_database(offline, sample):
    _, _, cursor = offline
    cursor.fetchone.return_value = ("other",)
    with storage.open_store() as store, pytest.raises(ValueError):
        store.save(*sample)
    cursor.execute.assert_called_once_with("SELECT current_database()")


def test_wrong_model(offline, sample):
    _, _, cursor = offline
    event, result = sample
    result.model.horizon_minutes = 30
    with storage.open_store() as store, pytest.raises(ValueError):
        store.save(event, result)
    cursor.execute.assert_not_called()


@pytest.mark.parametrize(
    "name,value",
    [
        ("DST_ENV", "production"),
        ("DST_PRODUCTION_ENABLED", "1"),
        ("DST_STREAMING_WRITE_ENABLED", "0"),
        ("DST_STREAMING_ARCHIVE_ID", "unknown"),
        ("DST_GOLD_TEST_PORT", "65536"),
    ],
)
def test_guards(offline, name, value):
    os.environ[name] = value
    with pytest.raises(ValueError), storage.open_store():
        pytest.fail("Connexion inattendue")
    offline[0].assert_not_called()
