from datetime import UTC, date, datetime
from unittest.mock import patch

import pytest

from pipelines.streaming.v2 import extract

DAY = date(2026, 7, 1)


def row(uid=1):
    return {
        "movement_id": uid,
        "target_date": DAY,
        "feature_version": "2026.1-h60-rolling",
        "direction": "arrival",
        "departure_airport": "AMS",
        "arrival_airport": "CDG",
        "scheduled_utc": datetime(2026, 7, 1, 0, 15, tzinfo=UTC),
        "decision_utc": datetime(2026, 6, 30, 23, 15, tzinfo=UTC),
        "prior_route_flights": 5,
        "prior_route_avg_delay_minutes": -1.5,
        "prior_route_delay_rate": 0.2,
        "aligned": True,
    }


@pytest.fixture
def database(monkeypatch):
    monkeypatch.setenv("DST_GOLD_TEST_PORT", "5433")
    with patch.object(extract.psycopg2, "connect") as connect:
        conn = connect.return_value
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchone.return_value = {"db": "dst_gold_test", "ro": "on"}
        cur.fetchall.return_value = [row()]
        yield connect, conn, cur


def test_read_only_and_projection(database):
    connect, conn, cur = database
    cur.fetchall.return_value = [dict(row(), is_delayed=1, actual_utc="ignored")]
    (event,) = extract.extract_events(DAY, DAY, horizon_minutes=60, limit=10)
    assert event.target_date == DAY
    assert event.payload.decision_utc.date() < DAY
    assert event.payload.prior_route_delay_rate == 0.2
    assert not {"is_delayed", "actual_utc"} & event.payload.model_dump().keys()
    options = connect.call_args.kwargs
    assert options["host"] == options["hostaddr"] == "127.0.0.1"
    assert options["dbname"] == "dst_gold_test" and options["port"] == 5433
    conn.set_session.assert_called_once_with(
        readonly=True, autocommit=False, isolation_level="REPEATABLE READ"
    )
    sql, params = cur.execute.call_args.args
    assert params == (DAY, DAY, 11)
    assert "ORDER BY f.decision_utc, m.movement_id" in sql
    assert "LEFT JOIN" in sql and "is_delayed" not in sql and "actual_utc" not in sql
    conn.rollback.assert_called_once()
    conn.commit.assert_not_called()
    conn.close.assert_called_once()


@pytest.mark.parametrize("port", ["", "0", "65536", "abc"])
def test_port(database, monkeypatch, port):
    monkeypatch.setenv("DST_GOLD_TEST_PORT", port)
    with pytest.raises(ValueError):
        extract.extract_events(DAY, DAY, horizon_minutes=60)
    database[0].assert_not_called()


def test_invalid_parameters(database):
    for start, end, horizon, limit in [
        (date(2025, 12, 31), DAY, 60, 10),
        (date(2026, 7, 2), DAY, 60, 10),
        (DAY, DAY, -1, 10),
        (DAY, DAY, 60, 0),
        (DAY, DAY, 60, 50001),
    ]:
        with pytest.raises(ValueError):
            extract.extract_events(start, end, horizon_minutes=horizon, limit=limit)
    database[0].assert_not_called()


@pytest.mark.parametrize("db,ro", [("other", "on"), ("dst_gold_test", "off")])
def test_wrong_connection(database, db, ro):
    _, conn, cur = database
    cur.fetchone.return_value = {"db": db, "ro": ro}
    with pytest.raises(ValueError):
        extract.extract_events(DAY, DAY, horizon_minutes=60)
    cur.execute.assert_called_once()
    conn.rollback.assert_called_once()
    conn.close.assert_called_once()


def test_empty_and_overflow(database):
    cur = database[2]
    cur.fetchall.return_value = []
    assert extract.extract_events(DAY, DAY, horizon_minutes=60) == []
    cur.fetchall.return_value = [row(), row(2)]
    with pytest.raises(ValueError, match="volumineux"):
        extract.extract_events(DAY, DAY, horizon_minutes=60, limit=1)


@pytest.mark.parametrize(
    "change",
    [
        {"aligned": False},
        {"movement_id": 1},
        {"target_date": date(2026, 7, 2)},
        {"feature_version": "2026.1-h60-2026-06-30T00:00:00+00:00"},
        {"prior_route_delay_rate": 1.1},
    ],
)
def test_invalid_second_row(database, change):
    database[2].fetchall.return_value = [row(), {**row(2), **change}]
    with pytest.raises(ValueError):
        extract.extract_events(DAY, DAY, horizon_minutes=60)


def test_wrong_horizon(database):
    with pytest.raises(ValueError, match="Horizon"):
        extract.extract_events(DAY, DAY, horizon_minutes=30)
