"""Cas synthétiques Silver. Aucun accès réseau."""

from datetime import datetime

import mongomock
import pytest

from pipelines.batch.silver.weather import UNITS
from pipelines.batch.silver.transform_silver import persist_test, prepare, transform

DAY = "2026-12-21"


def movement(number=756, direction="arrival", scheduled="07:10", actual="08:33"):
    times = {
        "scheduled": f"{DAY}T{scheduled}:00+01:00",
        "actual": f"{DAY}T{actual}:00+01:00",
        "actualTouchDownTime": f"{DAY}T08:26:00+01:00",
        "actualTakeOffTime": f"{DAY}T07:05:00+01:00",
    }
    legs = [
        {
            direction + "Information": {"airport": {"code": "CDG"}, "times": times},
            ("departure" if direction == "arrival" else "arrival") + "Information": {
                "airport": {"code": "FIH" if direction == "arrival" else "MAD"}
            },
        }
    ]
    return {
        "_id": number,
        "flight_id": str(number),
        "target_date_str": DAY,
        "airport": "CDG",
        "direction": direction,
        "source": "airfrance_klm",
        "raw_data": {"flightLegs": legs, "airline": {"code": "AF"}, "flightNumber": number},
    }


@pytest.mark.parametrize(
    "doc,delay,label",
    [
        (movement(), 83, 1),
        (movement(1000, "departure", "06:55", "06:54"), -1, 0),
        (movement(actual="07:25"), 15, 0),
        (movement(scheduled="00:59", actual="01:01"), 2, 0),
    ],
)
def test_delay_without_enrichment(doc, delay, label):
    (row,) = transform([doc], [], [])
    assert (row["delay_minutes"], row["is_delayed"]) == (delay, label)
    assert row["weather_status"] == "missing"
    assert row["opensky"]["match_status"] == "import_missing"


def test_exclusions():
    doc = movement()
    legs = doc["raw_data"]["flightLegs"]
    legs[0]["irregularity"] = {"cancelled": "Y"}
    (row,) = transform([doc], [], [])
    assert row["exclusion_reason"] == "cancelled"
    assert row["delay_minutes"] is None and row["is_delayed"] is None
    legs.append(legs[0])
    assert transform([doc], [], [])[0]["exclusion_reason"] == "ambiguous_segment"


def test_scheduled_weather_and_reverse_uniqueness():
    weather = {
        "_id": "w",
        "target_date_str": DAY,
        "raw_data": {
            "utc_offset_seconds": 0,
            "hourly_units": {"temperature_2m": "°C"},
            "hourly": {
                "time": [f"{DAY}T{hour:02d}:00" for hour in range(24)],
                "temperature_2m": list(range(24)),
            },
        },
    }
    obs = {
        "_id": "o",
        "direction": "arrival",
        "target_date_str": DAY,
        "raw_data": {
            "callsign": "AFR0756 ",
            "lastSeen": int(datetime.fromisoformat(f"{DAY}T07:41:00Z").timestamp()),
        },
    }
    doc = movement()
    doc["raw_data"]["flightLegs"].insert(0, {})
    (row,) = transform([doc], [weather], [obs])
    assert row["weather"]["temperature_2m"] == 6
    assert row["weather"]["visibility"] is None
    assert row["opensky"]["match_status"] == "unique_candidate"
    assert row["opensky"]["time_delta_seconds"] == 900
    other = dict(doc, _id=42, flight_id="42")
    rows = transform([doc, other], [weather], [obs])
    assert len(rows) == 2
    assert all(r["opensky"]["match_status"] == "ambiguous" for r in rows)


@pytest.fixture
def db():
    database = mongomock.MongoClient("127.0.0.1", 27018).dst_silver_test
    for doc in (movement(), movement(1000, "departure", "06:55", "06:54")):
        database.bronze_schedules.insert_one(doc)
        database.ingestion_logs.insert_one(
            {
                "source": "airfrance_klm",
                "airport": "CDG",
                "direction": doc["direction"],
                "target_date_str": DAY,
                "status": "SUCCESS",
                "stored_records": 1,
            }
        )
    return database


def test_replay_in_memory(db):
    rows = prepare(db, DAY)
    for _ in range(2):
        persist_test(db, rows)
    assert db.silver_movements.count_documents({}) == 2
    with pytest.raises(ValueError):
        transform([movement(), movement()], [], [])


@pytest.mark.parametrize(
    "flag,reason",
    [
        ({"aircraft": {"typeCode": "TRN"}}, "surface"),
        ({"aircraft": {"ownerAirlineCode": "2C"}}, "review_2c"),
        ({"irregularity": {"diverted": "Y"}}, "diverted"),
    ],
)
def test_review(flag, reason):
    doc = movement()
    doc["raw_data"]["flightLegs"][0].update(flag)
    (row,) = transform([doc], [], [])
    assert row["exclusion_reason"] == reason
    assert row["is_eligible"] is False
    assert row["delay_minutes"] is None


def test_bad_weather():
    weather = {
        "_id": "w",
        "target_date_str": DAY,
        "raw_data": {
            "utc_offset_seconds": 0,
            "hourly": {"time": [f"{DAY}T00:00"] * 24},
        },
    }
    with pytest.raises(ValueError, match="UTC"):
        transform([movement()], [weather], [])


def test_departure_and_missing_reference():
    doc = movement(1000, "departure", "06:55", "06:54")
    obs = {
        "_id": "d",
        "direction": "departure",
        "target_date_str": DAY,
        "raw_data": {
            "callsign": "AFR1000",
            "firstSeen": int(datetime.fromisoformat(f"{DAY}T06:04:00Z").timestamp()),
        },
    }
    (row,) = transform([doc], [], [obs])
    assert row["opensky"]["time_delta_seconds"] == -60
    del doc["raw_data"]["flightLegs"][0]["departureInformation"]["times"]["actualTakeOffTime"]
    (row,) = transform([doc], [], [obs])
    assert row["opensky"]["match_status"] == "no_runway_time"
    assert row["delay_minutes"] == -1


@pytest.mark.parametrize("case", ["missing_direction", "missing_log", "running", "wrong_count"])
def test_incomplete_af(db, case):
    query = {"direction": "departure"}
    if case == "missing_direction":
        db.bronze_schedules.delete_one(query)
    elif case == "missing_log":
        db.ingestion_logs.delete_one(query)
    elif case == "running":
        db.ingestion_logs.update_one(query, {"$set": {"status": "RUNNING"}})
    else:
        db.ingestion_logs.update_one(query, {"$set": {"stored_records": 2}})
    with pytest.raises(ValueError, match="AF-KLM"):
        prepare(db, DAY)


def test_compare_with_bronze_before_writing(db):
    rows = prepare(db, DAY)
    for invalid in (rows[:1], [rows[0], dict(rows[1], bronze_id="wrong")]):
        with pytest.raises(ValueError, match="Bronze"):
            persist_test(db, invalid)
    assert db.silver_movements.count_documents({}) == 0


def sky_batch(db, day, time, call):
    key = dict(source="opensky", airport="LFPG", target_date_str=day, direction="arrival")
    stamp = int(datetime.fromisoformat(f"{day}T{time}:00Z").timestamp())
    db.bronze_opensky.insert_one(
        {
            **key,
            "_id": day,
            "raw_data": {"callsign": call, "lastSeen": stamp},
        }
    )
    db.opensky_imports.insert_one({**key, "unique_records": 1, "observation_ids": [day]})
    db.ingestion_logs.insert_one({**key, "status": "SUCCESS", "stored_records": 1})


def arrival_sky(db):
    return next(row["opensky"] for row in prepare(db, DAY) if row["direction"] == "arrival")


def test_import_evidence(db):
    assert arrival_sky(db)["match_status"] == "import_missing"
    sky_batch(db, DAY, "07:26", "AFR999")
    assert arrival_sky(db)["match_status"] == "no_candidate"
    db.opensky_imports.update_one({}, {"$set": {"observation_ids": ["different"]}})
    assert arrival_sky(db)["match_status"] == "import_incomplete"


@pytest.mark.parametrize(
    "neighbor,ref,seen,delta",
    [
        ("2026-12-20", "00:05", "23:55", -600),
        ("2026-12-22", "23:55", "00:05", 600),
    ],
)
def test_midnight_and_reverse_uniqueness(db, neighbor, ref, seen, delta):
    field = "raw_data.flightLegs.0.arrivalInformation.times.actualTouchDownTime"
    db.bronze_schedules.update_one({"_id": 756}, {"$set": {field: f"{DAY}T{ref}:00Z"}})
    sky_batch(db, neighbor, seen, " afr0756 ")
    assert arrival_sky(db)["match_status"] == "import_incomplete"
    sky_batch(db, DAY, "12:00", "AFR999")
    match = arrival_sky(db)
    assert match["match_status"] == "unique_candidate"
    assert match["time_delta_seconds"] == delta
    other = movement()
    other.update(_id=42, target_date_str=neighbor)
    times = other["raw_data"]["flightLegs"][0]["arrivalInformation"]["times"]
    times["actualTouchDownTime"] = f"{neighbor}T{seen}:00Z"
    db.bronze_schedules.insert_one(other)
    assert arrival_sky(db)["match_status"] == "ambiguous"


def test_weather_visibility_is_optional():
    hourly = {name: [1] * 24 for name in UNITS if name != "visibility"}
    hourly["time"] = [f"{DAY}T{hour:02d}:00" for hour in range(24)]
    raw = {"hourly": hourly, "hourly_units": UNITS, "utc_offset_seconds": 0}
    weather = {"_id": "w", "target_date_str": DAY, "raw_data": raw}
    (row,) = transform([movement()], [weather], [])
    assert row["weather_status"] == "complete"
    assert row["weather_missing"] == ["visibility"]
    hourly["wind_speed_10m"][6] = None
    (row,) = transform([movement()], [weather], [])
    assert row["weather_status"] == "partial"
    assert row["weather_missing"] == ["wind_speed_10m", "visibility"]


def test_two_observations_for_one_flight_are_ambiguous():
    stamp = int(datetime.fromisoformat(f"{DAY}T07:26:00Z").timestamp())
    observations = [
        {
            "_id": number,
            "direction": "arrival",
            "target_date_str": DAY,
            "raw_data": {"callsign": call, "lastSeen": stamp},
        }
        for number, call in enumerate([" afr0756 ", "AFR756", "AFR756A"])
    ]
    (row,) = transform([movement()], [], observations)
    assert row["opensky"]["candidate_count"] == 2
    assert row["opensky"]["match_status"] == "ambiguous"
    assert row["opensky"]["bronze_id"] is None
