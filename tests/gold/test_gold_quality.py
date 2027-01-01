"""Contrôles de lots Gold synthétiques sans accès à une base."""

from datetime import UTC, date, datetime, timedelta

import pytest

from pipelines.batch.gold.aggregations import build_aggregations
from pipelines.batch.gold.features import build_features
from pipelines.batch.gold.quality import validate_gold

DAY = date(2026, 12, 21)
STAMP = datetime(2026, 12, 21, 12, tzinfo=UTC)


def movement(uid, day, arrival):
    planned = STAMP.replace(day=day.day)
    return {
        "source": "airfrance_klm",
        "airport": "CDG",
        "direction": "arrival" if arrival else "departure",
        "departure_airport": "FIH" if arrival else "CDG",
        "arrival_airport": "CDG" if arrival else "MAD",
        "target_date": day,
        "flight_id": uid,
        "bronze_id": uid,
        "transform_version": "2026.2",
        "scheduled_utc": planned,
        "actual_utc": planned + timedelta(minutes=16) if arrival else None,
        "silver_processed_at": planned + timedelta(hours=2),
        "is_eligible": arrival,
        "delay_minutes": 16 if arrival else None,
        "exclusion_reason": None if arrival else "cancelled",
        "weather_status": "missing",
        "opensky": {"match_status": "import_missing", "bronze_id": None},
    }


@pytest.fixture
def batch():
    days = [DAY, DAY + timedelta(days=1)]
    rows = [movement(f"{d}-{a}", d, a) for d in days for a in (True, False)]
    return {
        "movements": rows,
        "features": build_features(rows, horizon_minutes=60),
        "aggregations": build_aggregations(rows),
        "expected_by_day": {d.isoformat(): {"arrival": 1, "departure": 1} for d in days},
        "horizon_minutes": 60,
    }


def test_valid_batch(batch):
    report = validate_gold(**batch)
    assert report["movements"] == 4
    assert report["eligible"] == report["delayed"] == 2
    assert report["with_history"] == 1
    assert report["opensky_status"] == {"import_missing": 4}


def test_missing_day(batch):
    batch["expected_by_day"]["2026-12-23"] = {"arrival": 1, "departure": 1}
    with pytest.raises(ValueError, match="volumes"):
        validate_gold(**batch)


@pytest.mark.parametrize("field", ["actual_utc", "prior_route_flights", "is_delayed"])
def test_bad_feature(batch, field):
    first = batch["movements"][0]["bronze_id"]
    batch["features"][first][field] = 9
    with pytest.raises(ValueError, match="Variables ML"):
        validate_gold(**batch)


def test_cutoff_is_strict(batch):
    cutoff = batch["movements"][0]["silver_processed_at"]
    batch["history_cutoff_utc"] = cutoff
    batch["features"] = build_features(
        batch["movements"], horizon_minutes=60, history_cutoff_utc=cutoff
    )
    assert validate_gold(**batch)["with_history"] == 0


@pytest.mark.parametrize("table", ["gold_daily_kpis", "gold_route_stats", "gold_hourly_traffic"])
def test_duplicate_aggregate(batch, table):
    rows = batch["aggregations"][table]
    rows.append(rows[0].copy())
    with pytest.raises(ValueError, match="dupliquée"):
        validate_gold(**batch)


def test_bad_total(batch):
    batch["aggregations"]["gold_daily_kpis"][0]["total_movements"] += 1
    with pytest.raises(ValueError, match="gold_daily_kpis"):
        validate_gold(**batch)


def test_reused_opensky_candidate(batch):
    for row in batch["movements"][::2]:
        row["opensky"] = {
            "match_status": "unique_candidate",
            "candidate_count": 1,
            "import_status": "complete",
            "bronze_id": "shared",
        }
    with pytest.raises(ValueError, match="OpenSky"):
        validate_gold(**batch)


def test_retrospective_history_is_explicit(batch):
    for row in batch["movements"]:
        row["silver_processed_at"] = STAMP + timedelta(days=10)
    batch["features"] = build_features(batch["movements"], horizon_minutes=60)
    assert validate_gold(**batch)["with_history"] == 0
    for lag, expected in [(30, 1), (1364, 0)]:
        batch["simulated_lag_minutes"] = lag
        batch["features"] = build_features(
            batch["movements"], horizon_minutes=60, simulated_lag_minutes=lag
        )
        assert validate_gold(**batch)["with_history"] == expected
        assert all(
            f["feature_version"].endswith(f"-simlag{lag}") for f in batch["features"].values()
        )


@pytest.mark.parametrize(
    "table,field",
    [
        ("gold_daily_kpis", "cancelled_movements"),
        ("gold_route_stats", "median_delay_minutes"),
        ("gold_hourly_traffic", "scheduled_movements"),
    ],
)
def test_independent_kpis(batch, table, field):
    batch["aggregations"][table][0][field] += 1
    with pytest.raises(ValueError, match=table):
        validate_gold(**batch)


def test_delay_threshold_agrees_across_gold_tables(batch):
    rows = batch["movements"]
    first = rows[0]
    first.update(delay_minutes=15, actual_utc=STAMP + timedelta(minutes=15))
    rows.append(movement("second", DAY, True))
    batch["expected_by_day"][DAY.isoformat()]["arrival"] = 2
    batch["features"] = build_features(rows, horizon_minutes=60)
    batch["aggregations"] = build_aggregations(rows)

    report = validate_gold(**batch)
    assert (report["eligible"], report["delayed"]) == (3, 2)
    assert batch["features"][first["bronze_id"]]["is_delayed"] == 0
    assert batch["features"]["second"]["is_delayed"] == 1
    tomorrow = batch["features"][rows[2]["bronze_id"]]
    assert tomorrow["prior_route_delay_rate"] == 0.5
    for table in ("gold_daily_kpis", "gold_route_stats"):
        today = batch["aggregations"][table][0]
        assert today["eligible_movements"] == 2
        assert today["delayed_movements"] == 1
        assert today["avg_delay_minutes"] == 15.5
