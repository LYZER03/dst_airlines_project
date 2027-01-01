"""First publication and replay, using synthetic data and no live connections."""

from unittest.mock import MagicMock

import pytest

from pipelines.batch.gold import publish_2026 as pub
from pipelines.batch.silver.transform_silver import AF, transform


@pytest.fixture
def db():
    from datetime import UTC, datetime

    day = "2026-07-01"
    docs = []
    for side in ("arrival", "departure"):
        times = {"scheduled": day + "T12:00:00Z", "actual": day + "T12:20:00Z"}
        leg = {
            "arrivalInformation": {"airport": {"code": "CDG" if side == "arrival" else "AMS"}},
            "departureInformation": {"airport": {"code": "AMS" if side == "arrival" else "CDG"}},
        }
        leg[side + "Information"]["times"] = times
        docs.append(
            dict(
                AF,
                _id=side,
                flight_id=side,
                direction=side,
                target_date_str=day,
                raw_data={"flightLegs": [leg], "airline": {"code": "AF"}, "flightNumber": 1},
            )
        )
    db = MagicMock()
    db.name = pub.DATABASE
    db.client.address = pub.HOST
    db.bronze_schedules.distinct.return_value = [day]
    db.bronze_schedules.find.return_value = docs
    db.ingestion_logs.find.return_value = [{"status": "SUCCESS", "stored_records": 1}]
    silver = db[pub.COLLECTION]
    silver.distinct.return_value = [day]
    silver.find.return_value = [
        dict(row, processed_at=datetime(2027, 1, 1, tzinfo=UTC)) for row in transform(docs, [], [])
    ]
    return db


@pytest.fixture
def connect(monkeypatch):
    for name in ("PGPASSWORD", "PGHOSTADDR", "PGSERVICE", "PGOPTIONS"):
        monkeypatch.delenv(name, raising=False)
    fake = MagicMock()
    monkeypatch.setattr(pub.psycopg2, "connect", fake)
    return fake


def test_preview_and_wrong_digest(db, connect):
    result = pub.run(db)
    assert result["status"] == "DRY_RUN"
    assert result["quality"]["eligible"] == 2
    assert result["quality"]["with_history"] == 0
    assert result["history_mode"] == "strict"
    db[pub.COLLECTION].find.return_value.reverse()
    assert pub.run(db)["sha256"] == result["sha256"]
    with pytest.raises(ValueError, match="Empreinte"):
        pub.run(db, "invalid")
    connect.assert_not_called()


def test_invalid_source(db, connect):
    db.client.address = ("127.0.0.1", 27018)
    with pytest.raises(ValueError, match="Source"):
        pub.run(db)
    connect.assert_not_called()


def test_wrong_bronze_identity(db):
    db[pub.COLLECTION].find.return_value[0]["bronze_id"] = "alien"
    with pytest.raises(ValueError):
        pub.run(db)


def test_wrong_role(db, connect):
    conn = connect.return_value
    cur = conn.cursor.return_value.__enter__.return_value
    cur.fetchone.return_value = (pub.DB, "dst_admin", "dst_admin", 5432)
    with pytest.raises(ValueError, match="PostgreSQL"):
        pub.run(db, pub.run(db)["sha256"])
    assert conn.__exit__.call_args.args[0] is ValueError
    conn.close.assert_called_once()


def test_partial_target(db, connect):
    cur = connect.return_value.cursor.return_value.__enter__.return_value
    cur.fetchone.side_effect = [(pub.DB, pub.USER, pub.USER, 5432)] + [(1,)] * 5
    with pytest.raises(ValueError, match="Lot Gold"):
        pub.run(db, pub.run(db)["sha256"])


def test_initial_load_replay_and_drift(db, connect, monkeypatch):
    digest = pub.run(db)["sha256"]
    stored = {}
    cur = connect.return_value.cursor.return_value.__enter__.return_value
    cur.fetchall.return_value = [("arrival", 11), ("departure", 12)]

    def insert(cursor, table, rows):
        assert table not in stored
        stored[table] = [tuple(row[k] for k in pub.COLUMNS[table]) for row in rows]

    def publish():
        counts = [(len(stored.get(k, [])),) for k in pub.COLUMNS]
        cur.fetchone.side_effect = [(pub.DB, pub.USER, pub.USER, 5432)] + counts
        streams = iter(pub.COLUMNS)
        cur.__iter__.side_effect = lambda: iter(stored[next(streams)])
        return pub.run(db, digest)["status"]

    monkeypatch.setattr(pub, "_upsert", insert)
    assert publish() == "PUBLISHED"
    assert publish() == "UNCHANGED"
    table = "gold_hourly_traffic"
    stored[table][0] = (*stored[table][0][:-1], 999)
    with pytest.raises(ValueError, match="Contenu"):
        publish()
    assert connect.return_value.__exit__.call_args.args[0] is ValueError


def test_ambient_password_refused(db, connect, monkeypatch):
    monkeypatch.setenv("PGPASSWORD", "test-only")
    with pytest.raises(ValueError, match="ambiante"):
        pub.run(db, pub.run(db)["sha256"])
    connect.assert_not_called()


def test_missing_silver_day(db):
    db[pub.COLLECTION].distinct.return_value = []
    with pytest.raises(ValueError, match="Journées"):
        pub.run(db)
