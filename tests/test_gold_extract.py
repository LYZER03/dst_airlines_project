"""Tests isolés de la lecture Gold, sans serveur MongoDB."""

from datetime import UTC, date, datetime, timedelta

import mongomock
import pytest
from bson import ObjectId

from pipelines.batch.gold.extract import extract_day

DAY = "2026-12-21"
COUNTS = {"arrival": 1, "departure": 1}


@pytest.fixture
def db():
    database = mongomock.MongoClient("127.0.0.1", 27018).dst_silver_test
    planned = datetime(2026, 12, 21, 6, 10, tzinfo=UTC)
    for direction in COUNTS:
        eligible = direction == "arrival"
        database.silver_movements.insert_one(
            {
                "source": "airfrance_klm",
                "airport": "CDG",
                "direction": direction,
                "target_date_str": DAY,
                "flight_id": direction,
                "bronze_id": ObjectId(),
                "airline": "AF",
                "flight_number": 756 if eligible else 1000,
                "departure_airport": "FIH" if eligible else "CDG",
                "arrival_airport": "CDG" if eligible else "MAD",
                "aircraft_type": None,
                "scheduled_utc": planned,
                "actual_utc": planned + timedelta(minutes=83) if eligible else None,
                "runway_utc": None,
                "is_eligible": eligible,
                "exclusion_reason": None if eligible else "cancelled",
                "delay_minutes": 83 if eligible else None,
                "is_delayed": 1 if eligible else None,
                "weather": {"bronze_id": ObjectId(), "visibility": None},
                "weather_status": "partial",
                "weather_missing": ["visibility"],
                "opensky": {
                    "import_status": "not_applicable",
                    "match_status": "no_runway_time" if eligible else "excluded",
                    "candidate_count": 0,
                },
                "processed_at": planned + timedelta(days=1),
                "transform_version": "2026.2",
            }
        )
    return database


def test_mapping(db):
    arrival, departure = extract_day(db, DAY, expected_counts=COUNTS)
    assert arrival["target_date"] == date(2026, 12, 21)
    assert arrival["scheduled_utc"].tzinfo is UTC
    assert arrival["delay_minutes"] == 83
    assert arrival["flight_number"] == "756"
    assert isinstance(arrival["weather"]["bronze_id"], str)
    assert arrival["weather"]["visibility"] is None
    assert "is_delayed" not in arrival
    assert departure["delay_minutes"] is None
    assert departure["exclusion_reason"] == "cancelled"


@pytest.mark.parametrize(
    "change",
    [
        {"is_delayed": 0},
        {"delay_minutes": 82},
        {"transform_version": "2025"},
        {"processed_at": datetime(2026, 12, 25)},
    ],
)
def test_inconsistent_batch(db, change):
    db.silver_movements.update_one({"direction": "arrival"}, {"$set": change})
    with pytest.raises(ValueError):
        extract_day(db, DAY, expected_counts=COUNTS)


def test_missing_direction(db):
    db.silver_movements.delete_one({"direction": "departure"})
    with pytest.raises(ValueError, match="Volumes"):
        extract_day(db, DAY, expected_counts=COUNTS)


def test_duplicate(db):
    duplicate = db.silver_movements.find_one({"direction": "arrival"})
    del duplicate["_id"]
    db.silver_movements.insert_one(duplicate)
    with pytest.raises(ValueError, match="Doublon"):
        extract_day(db, DAY, expected_counts={"arrival": 2, "departure": 1})


def test_reject_other_database(db):
    with pytest.raises(ValueError, match="isolée"):
        extract_day(db.client.dst_airlines, DAY, expected_counts=COUNTS)
