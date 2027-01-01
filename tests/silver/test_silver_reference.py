import json
from datetime import UTC, datetime

import mongomock
import pytest

from pipelines.batch.silver.export_reference import build_reference, export_reference
from pipelines.batch.silver.transform_silver import read_verified_day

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


def test_counts_by_direction_and_mismatched_log(db):
    arrival = {"direction": "arrival"}
    extra = db.bronze_schedules.find_one(arrival)
    extra.update(_id="second", flight_id="second")
    db.bronze_schedules.insert_one(extra)
    movement = db.silver_movements.find_one(arrival)
    movement.update(_id="second", bronze_id="second", flight_id="second")
    db.silver_movements.insert_one(movement)

    with pytest.raises(ValueError, match="journal AF-KLM"):
        read_verified_day(db, DAY)

    db.ingestion_logs.update_one(arrival, {"$set": {"stored_records": 2}})
    rows, counts = read_verified_day(db, DAY)
    assert counts == {"arrival": 2, "departure": 1}
    assert {row["bronze_id"] for row in rows} == {"arrival", "second", "departure"}


def test_swapped_ids_with_unchanged_counts(db):
    for side, wrong_id in [("arrival", "departure"), ("departure", "arrival")]:
        db.silver_movements.update_one({"direction": side}, {"$set": {"bronze_id": wrong_id}})
    with pytest.raises(ValueError, match="Bronze et Silver"):
        read_verified_day(db, DAY)


def test_missing_day(db, tmp_path):
    db.silver_movements.delete_many({})
    path = tmp_path / "p1.json"
    with pytest.raises(ValueError):
        export_reference(db, path)
    assert not path.exists()


def test_reference_ignores_days_outside_2026(db):
    for day in ("2025-12-31", "2027-01-01"):
        db.bronze_schedules.insert_one(
            dict(source="airfrance_klm", airport="CDG", target_date_str=day)
        )
    assert build_reference(db) == {DAY: {"arrival": 1, "departure": 1}}
