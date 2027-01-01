from datetime import date
from unittest.mock import Mock

import mongomock
import pytest

from pipelines.batch import backfill_weather as job
from pipelines.batch import ingestion_weather
from pipelines.batch.bronze import ingestion_tracker

DAYS = ["2026-06-26", "2026-12-19", "2026-12-20", "2026-12-21"]
CLI = ["backfill_weather", "--schedules-db", "dst_airlines", "--target-db", "dst_airlines_test"]


@pytest.fixture
def env(monkeypatch):
    client = mongomock.MongoClient()
    target = client.dst_airlines_test
    source = client.dst_airlines.bronze_schedules
    for module in (job, ingestion_tracker, ingestion_weather):
        monkeypatch.setattr(module, "get_mongo_db", lambda: target)
    for day in reversed(DAYS):
        for direction in ("arrival", "departure"):
            source.insert_one(
                dict(
                    source="airfrance_klm", airport="CDG", direction=direction, target_date_str=day
                )
            )
    source.insert_one(
        dict(
            source="airfrance_klm",
            airport="ORY",
            direction="departure",
            target_date_str="2026-01-01",
        )
    )

    def fetch(day):
        return dict(
            source="open-meteo",
            target_date_str=day,
            params={"latitude": 49.0097, "longitude": 2.5479},
            raw_data={"hourly": {"temperature_2m": [20] * 24}},
        )

    fake = Mock(side_effect=fetch)
    monkeypatch.setattr(ingestion_weather, "fetch_day", fake)
    return source, target, fake


def test_replay(env, monkeypatch):
    source, target, fake = env
    ingestion_weather.ingest_day(DAYS[0])
    assert job.plan(source, target) == DAYS[1:]
    assert job.plan(source, target, date(2026, 12, 20), date(2026, 12, 20)) == [DAYS[2]]
    monkeypatch.setattr("sys.argv", CLI + ["--limit", "2", "--execute"])
    assert job.main() == 0
    assert job.plan(source, target) == DAYS[3:]
    assert job.main() == job.main() == 0
    assert fake.call_count == 4
    assert target.bronze_weather.count_documents({}) == 4
    assert source.database.list_collection_names() == ["bronze_schedules"]


def test_simulation(env, monkeypatch):
    source, target, fake = env
    monkeypatch.setattr("sys.argv", CLI)
    assert job.main() == 0
    assert target.list_collection_names() == []
    fake.assert_not_called()


def test_partial_failure(env, monkeypatch):
    source, target, fake = env
    fetch = fake.side_effect

    def flaky(day):
        if day == DAYS[1]:
            raise TimeoutError()
        return fetch(day)

    fake.side_effect = flaky
    monkeypatch.setattr("sys.argv", CLI + ["--execute"])
    assert job.main() == 1
    assert job.plan(source, target) == [DAYS[1]]
    fake.side_effect = fetch
    assert job.main() == 0
    assert fake.call_count == 5


def test_inconsistent_log(env):
    source, target, _ = env
    ingestion_weather.ingest_day(DAYS[0])
    target.bronze_weather.delete_one({})
    with pytest.raises(RuntimeError):
        job.plan(source, target)


@pytest.mark.parametrize(
    "args",
    [
        ["--limit", "0"],
        ["--target-db", "dst_airlines"],
        ["--start-date", "2026-12-21", "--end-date", "2026-12-19"],
    ],
)
def test_guard(env, monkeypatch, args):
    monkeypatch.setattr("sys.argv", CLI + args + ["--execute"])
    with pytest.raises(SystemExit):
        job.main()
    env[2].assert_not_called()
