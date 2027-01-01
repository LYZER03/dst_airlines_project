from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import mongomock
import pytest
import requests

from pipelines.batch import ingestion_weather
from pipelines.batch.bronze import ingestion_tracker
from pipelines.batch.bronze import open_meteo

DAY = "2026-06-26"


@pytest.fixture
def weather(monkeypatch):
    db = mongomock.MongoClient().dst_airlines_test
    for module in (ingestion_tracker, ingestion_weather):
        monkeypatch.setattr(module, "get_mongo_db", lambda: db)
    data = {
        "utc_offset_seconds": 0,
        "generationtime_ms": 1,
        "hourly_units": {v: "unit" for v in open_meteo.HOURLY_VARIABLES},
        "hourly": {v: [20] * 24 for v in open_meteo.HOURLY_VARIABLES},
    }
    data["hourly"]["time"] = [f"{DAY}T{i:02d}:00" for i in range(24)]
    get = Mock()
    get.return_value.json.return_value = data
    monkeypatch.setattr(requests.Session, "get", get)
    return db, data, get


def test_replay_and_variants(weather):
    db, data, get = weather
    ingest = ingestion_weather.ingest_day
    assert ingest(DAY) == "INSERTED"
    assert ingest(DAY) == "SKIPPED"
    assert get.call_count == 1
    data["generationtime_ms"] = 99
    assert ingest(DAY, force=True) == "UNCHANGED"
    data["hourly"]["temperature_2m"][0] = 35
    for _ in range(2):
        assert ingest(DAY, force=True) == "VARIANT"
    assert db.bronze_weather.count_documents({}) == 1
    assert db.bronze_weather_variants.count_documents({}) == 1
    original = db.bronze_weather.find_one()
    variant = db.bronze_weather_variants.find_one()
    assert original["raw_data"]["hourly"]["temperature_2m"][0] == 20
    assert variant["raw_data"]["hourly"]["temperature_2m"][0] == 35
    assert variant["original_id"] == original["_id"]
    assert db.ingestion_logs.find_one()["status"] == "SUCCESS"


@pytest.mark.parametrize("issue", ["hours", "offset", "unit", "length", "empty"])
def test_invalid_response(weather, issue):
    db, data, _ = weather
    if issue == "hours":
        data["hourly"]["time"].reverse()
    elif issue == "offset":
        data["utc_offset_seconds"] = 3600
    elif issue == "unit":
        data["hourly_units"]["cloud_cover"] = "undefined"
    elif issue == "length":
        data["hourly"]["snowfall"].pop()
    else:
        data["hourly"]["cloud_cover"] = [None] * 24
    with pytest.raises(ValueError):
        ingestion_weather.ingest_day(DAY)
    assert db.bronze_weather.count_documents({}) == 0
    assert db.ingestion_logs.find_one()["status"] == "FAILED"


def test_recovery(weather):
    db, data, get = weather
    get.side_effect = requests.Timeout()
    with pytest.raises(requests.Timeout):
        ingestion_weather.ingest_day(DAY)
    get.side_effect = None
    data["hourly"]["temperature_2m"][2] = None
    assert ingestion_weather.ingest_day(DAY) == "INSERTED"
    assert db.ingestion_logs.find_one()["attempts"] == 2
    assert db.bronze_weather.find_one()["raw_data"]["hourly"]["temperature_2m"][2] is None


def test_simulation(weather, monkeypatch):
    db, _, get = weather
    monkeypatch.setattr("sys.argv", ["weather", "--date", DAY])
    ingestion_weather.main()
    get.assert_not_called()
    assert db.list_collection_names() == []


def test_force_respects_active_lock_and_expired_run_cannot_finish(weather):
    db, _, get = weather
    tracker = ingestion_tracker.IngestionTracker()
    run_id = tracker.start("open-meteo", "CDG", "weather:archive_v2", DAY)
    with pytest.raises(RuntimeError):
        ingestion_weather.ingest_day(DAY, force=True)
    get.assert_not_called()

    expired = datetime.now(timezone.utc) - timedelta(minutes=31)
    db.ingestion_logs.update_one({"run_id": run_id}, {"$set": {"started_at": expired}})
    assert ingestion_weather.ingest_day(DAY) == "INSERTED"
    with pytest.raises(RuntimeError):
        tracker.fail(run_id, TimeoutError())
    log = db.ingestion_logs.find_one()
    assert log["status"] == "SUCCESS"
    assert log["attempts"] == 2
    assert log["run_id"] != run_id


def test_missing_document_after_success_blocks_replay(weather):
    db, _, get = weather
    ingestion_weather.ingest_day(DAY)
    db.bronze_weather.delete_one({})
    with pytest.raises(RuntimeError):
        ingestion_weather.ingest_day(DAY)
    assert get.call_count == 1
