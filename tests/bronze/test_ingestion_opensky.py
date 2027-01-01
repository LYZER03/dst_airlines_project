import json
from datetime import UTC, date, datetime
from unittest.mock import Mock

import mongomock
import pytest
from pymongo.errors import AutoReconnect

from pipelines.batch import ingestion_opensky as job
from pipelines.batch.bronze import ingestion_tracker

DAY = date(2026, 12, 21)
START = int(datetime(2026, 12, 21, tzinfo=UTC).timestamp())


@pytest.fixture
def env(tmp_path, monkeypatch):
    client = mongomock.MongoClient()
    monkeypatch.setattr(job, "ROOT", tmp_path)
    monkeypatch.setattr(ingestion_tracker, "get_mongo_db", lambda: job.get_mongo_db())
    monkeypatch.setattr(job, "get_mongo_db", lambda: client.dst_airlines_test)
    (tmp_path / "incoming").mkdir()
    return client


def export(direction="arrival", count=2):
    rows = [
        dict(
            icao24="a1b2c3",
            callsign=None,
            firstSeen=START - 20 + i,
            lastSeen=START + 5000 + i,
            estArrivalAirport="LFPG",
            estDepartureAirport="LFPG",
        )
        for i in range(count)
    ]
    doc = dict(
        source="opensky",
        airport="LFPG",
        direction=direction,
        target_date_str=str(DAY),
        params=dict(airport="LFPG", begin=START, end=START + 86399),
        extracted_at="2026-12-24T00:00:00+00:00",
        raw_data=rows,
    )
    path = job.ROOT / "incoming" / f"LFPG_{DAY}_{direction}_{'a' * 32}.json"
    path.write_text(json.dumps(doc))
    return path, doc


def test_simulate(env, monkeypatch):
    path, _ = export()
    monkeypatch.setattr(job, "get_mongo_db", Mock(side_effect=AssertionError))
    monkeypatch.setattr("sys.argv", ["cli", "--date", str(DAY)])
    assert job.main() == 0
    assert path.exists()


def test_mismatch(env, monkeypatch):
    monkeypatch.setattr(
        "sys.argv", ["cli", "--date", str(DAY), "--execute", "--target-db", "dst_airlines"]
    )
    with pytest.raises(SystemExit):
        job.main()
    assert env.dst_airlines_test.list_collection_names() == []


def test_replay(env):
    db = env.dst_airlines_test
    for direction, n in [("arrival", 673), ("departure", 624)]:
        path, _ = export(direction, n)
        for _ in range(2):
            job.process(path, DAY, db)
        assert path.exists()
    assert db.bronze_opensky.count_documents({}) == 1297
    assert db.opensky_imports.count_documents({}) == 2
    assert db.ingestion_logs.count_documents({"status": "SUCCESS", "inserted_records": 0}) == 2


def test_duplicate_and_revision(env):
    db = env.dst_airlines_test
    path, doc = export()
    doc["raw_data"].append(doc["raw_data"][0].copy())
    path.write_text(json.dumps(doc))
    job.process(path, DAY, db)
    assert db.bronze_opensky.count_documents({}) == 2
    doc["raw_data"][0]["callsign"] = "AFR1"
    path.write_text(json.dumps(doc))
    job.process(path, DAY, db)
    assert db.bronze_opensky.count_documents({}) == 3
    assert db.opensky_imports.count_documents({}) == 2


@pytest.mark.parametrize(
    "field,value", [("icao24", "bad"), ("firstSeen", START + 9999), ("estArrivalAirport", "EGLL")]
)
def test_bad_row(env, field, value):
    path, doc = export()
    doc["raw_data"][1][field] = value
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError):
        job.process(path, DAY, env.dst_airlines)
    assert (job.ROOT / "failed" / path.name).exists()
    assert env.dst_airlines.list_collection_names() == []


def test_recover(env, monkeypatch):
    path, _ = export()
    db = env.dst_airlines
    monkeypatch.setattr(job, "get_mongo_db", lambda: db)
    with monkeypatch.context() as m:
        m.setattr(db.opensky_imports, "update_one", Mock(side_effect=AutoReconnect()))
        with pytest.raises(AutoReconnect):
            job.process(path, DAY, db)
    assert path.exists()
    assert db.ingestion_logs.find_one()["status"] == "FAILED"
    job.process(path, DAY, db)
    assert not path.exists()
    assert (job.ROOT / "processed" / path.name).exists()
    assert db.bronze_opensky.count_documents({}) == 2
    assert db.ingestion_logs.find_one()["status"] == "SUCCESS"


def test_archive_collision(env):
    path, _ = export()
    folder = job.ROOT / "processed"
    folder.mkdir()
    dest = folder / path.name
    dest.write_bytes(b"other")
    with pytest.raises(RuntimeError):
        job.archive(path, folder, path.read_bytes())
    assert path.exists() and dest.read_bytes() == b"other"
