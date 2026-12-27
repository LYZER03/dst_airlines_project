import json
from datetime import UTC, datetime

import mongomock
import pytest

from pipelines.batch.silver.export_reference import build_reference, export_reference

DAY = "2026-12-21"


@pytest.fixture
def db():
    database = mongomock.MongoClient("127.0.0.1", 27018).dst_silver_test
    for side in ("arrival", "departure"):
        key = dict(source="airfrance_klm", airport="CDG", target_date_str=DAY, direction=side)
        database.ingestion_logs.insert_one(dict(key, status="SUCCESS", stored_records=1))
        doc = dict(key, flight_id=side)
        database.bronze_schedules.insert_one(dict(doc, _id=side))
        database.silver_movements.insert_one(
            dict(
                doc,
                bronze_id=side,
                is_eligible=True,
                delay_minutes=16,
                is_delayed=1,
                processed_at=datetime(2026, 12, 22, tzinfo=UTC),
                transform_version="2026.2",
                opensky={"bronze_id": None},
            )
        )
    return database


def test_reference(db, tmp_path):
    path = tmp_path / "p1.json"
    export_reference(db, path)
    assert json.loads(path.read_text()) == {DAY: {"arrival": 1, "departure": 1}}
    with pytest.raises(FileExistsError):
        export_reference(db, path)


def test_wrong_identity(db):
    db.silver_movements.update_one({}, {"$set": {"bronze_id": "wrong"}})
    with pytest.raises(ValueError):
        build_reference(db)


def test_missing_day(db, tmp_path):
    db.silver_movements.delete_many({})
    path = tmp_path / "p1.json"
    with pytest.raises(ValueError):
        export_reference(db, path)
    assert not path.exists()
