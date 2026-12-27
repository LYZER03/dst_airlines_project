"""Contrat du chargeur sans serveur. La transaction réelle reste à tester sur PostgreSQL."""

from unittest.mock import MagicMock

import pytest
from psycopg2.extensions import TRANSACTION_STATUS_IDLE

from pipelines.batch.gold import load


@pytest.fixture
def batch(monkeypatch):
    monkeypatch.setattr(load, "validate_gold", MagicMock(return_value={"eligible": 1}))
    connection = MagicMock()
    connection.closed = 0
    connection.autocommit = False
    connection.info.dbname = load.TEST_DATABASE
    connection.get_transaction_status.return_value = TRANSACTION_STATUS_IDLE
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = [("a", 42)]
    cursor.fetchone.side_effect = [(load.TEST_DATABASE,), (1,), (1,), (1,), (1,), (1,)]
    return {
        "movements": [{"bronze_id": "a"}],
        "features": {"a": {"is_delayed": 1}},
        "aggregations": {name: [{}] for name in load.KEYS},
        "expected_by_day": {"2026-12-21": {"arrival": 1, "departure": 1}},
        "horizon_minutes": 60,
        "connection": connection,
    }


def test_default_does_not_touch_database(batch):
    assert load.load_gold(**batch)["mode"] == "dry_run"
    load.validate_gold.assert_called_once()
    batch["connection"].cursor.assert_not_called()
    batch["connection"].__enter__.assert_not_called()


def test_quality_failure_before_transaction(batch):
    load.validate_gold.side_effect = ValueError("Lot invalide")
    with pytest.raises(ValueError, match="Lot invalide"):
        load.load_gold(**batch, execute=True)
    batch["connection"].__enter__.assert_not_called()


@pytest.mark.parametrize("case", ["autocommit", "other_db", "busy", "closed"])
def test_connection_guard(batch, case):
    conn = batch["connection"]
    if case == "other_db":
        conn.info.dbname = "dst_db"
    elif case == "busy":
        conn.get_transaction_status.return_value = 2
    else:
        setattr(conn, case, True)
    with pytest.raises(ValueError):
        load.load_gold(**batch, execute=True)
    conn.__enter__.assert_not_called()


def test_server_database_guard(batch, monkeypatch):
    write = MagicMock()
    monkeypatch.setattr(load, "_upsert", write)
    cursor = batch["connection"].cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [("dst_db",)]
    with pytest.raises(ValueError, match="PostgreSQL"):
        load.load_gold(**batch, execute=True)
    write.assert_not_called()


def test_id_mapping_and_order(batch, monkeypatch):
    write = MagicMock()
    monkeypatch.setattr(load, "_upsert", write)
    result = load.load_gold(**batch, execute=True)
    assert result["counts"] == dict.fromkeys(load.COLUMNS, 1)
    assert [call.args[1] for call in write.call_args_list] == list(load.COLUMNS)
    assert write.call_args_list[1].args[2] == [{"is_delayed": 1, "movement_id": 42}]
    assert "movement_id" not in batch["features"]["a"]
    batch["connection"].__exit__.assert_called_once_with(None, None, None)


def test_stale_rows_propagate_error(batch, monkeypatch):
    monkeypatch.setattr(load, "_upsert", MagicMock())
    conn = batch["connection"]
    cursor = conn.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [(load.TEST_DATABASE,), (1,), (1,), (2,)]
    with pytest.raises(ValueError, match="gold_daily_kpis"):
        load.load_gold(**batch, execute=True)
    assert conn.__exit__.call_args.args[0] is ValueError


def test_generated_columns_excluded():
    assert {"movement_id", "is_delayed"}.isdisjoint(load.COLUMNS[load.MOVEMENTS])
    assert "scheduled_hour_utc" not in load.COLUMNS[load.FEATURES]
    for table in load.COLUMNS:
        sql = load._statement(table)
        assert "ON CONFLICT" in sql and "DO UPDATE" in sql
        assert "delay_rate" not in load.COLUMNS[table]
        assert set(load.CONFLICT[table]).issubset(load.COLUMNS[table])
