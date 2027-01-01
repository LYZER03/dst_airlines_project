"""Cas synthétiques des indicateurs Gold, sans MongoDB ni PostgreSQL."""

from datetime import UTC, date, datetime, timedelta

import pytest

from pipelines.batch.gold.aggregations import build_aggregations

DAY = date(2026, 12, 21)
SCHEDULE = datetime.fromisoformat("2026-12-21T00:35:00+01:00")
HOUR = datetime(2026, 12, 20, 23, tzinfo=UTC)


def movement(uid, delay=None, reason=None, **changes):
    return {
        "flight_id": uid,
        "bronze_id": uid,
        "target_date": DAY,
        "direction": "arrival",
        "departure_airport": "FIH",
        "arrival_airport": "CDG",
        "scheduled_utc": SCHEDULE,
        "delay_minutes": delay,
        "is_eligible": reason is None,
        "exclusion_reason": reason,
        **changes,
    }


def test_signed_delays_and_strict_threshold():
    rows = [movement("a", -1), movement("b", 15), movement("c", 16), movement("d", 90)]
    result = build_aggregations(rows)
    assert result == build_aggregations(reversed(rows))
    (daily,) = result["gold_daily_kpis"]
    (route,) = result["gold_route_stats"]
    assert daily["total_movements"] == 4
    for stats in (daily, route):
        assert stats["eligible_movements"] == 4
        assert stats["delayed_movements"] == 2
        assert stats["avg_delay_minutes"] == 30
        assert "delay_rate" not in stats
    assert route["median_delay_minutes"] == 15.5


def test_exclusions_and_missing_schedule():
    rows = [
        movement("a", reason="cancelled"),
        movement("b", reason="surface"),
        movement("c", reason="review_2c"),
        movement("d", reason="ambiguous_segment"),
        movement("e", reason="missing_segment"),
        movement("f", reason="diverted"),
        movement("g", reason="missing_times", scheduled_utc=None),
        movement("h", reason="missing_times"),
    ]
    result = build_aggregations(rows)
    (daily,) = result["gold_daily_kpis"]
    assert daily["total_movements"] == 8
    assert daily["cancelled_movements"] == 1
    assert daily["eligible_movements"] == daily["delayed_movements"] == 0
    assert daily["avg_delay_minutes"] is None
    assert result["gold_route_stats"] == []
    assert result["gold_hourly_traffic"] == [
        {"scheduled_hour_utc": HOUR, "direction": "arrival", "scheduled_movements": 3}
    ]


def test_utc_midnight_and_direction():
    rows = [
        movement("a", 16),
        movement("b", 10, target_date=DAY - timedelta(days=1), scheduled_utc=HOUR),
        movement("c", 0, direction="departure", departure_airport="CDG", arrival_airport="MAD"),
    ]
    result = build_aggregations(rows)
    assert len(result["gold_daily_kpis"]) == 3
    assert len(result["gold_route_stats"]) == 3
    assert result["gold_hourly_traffic"] == [
        {"scheduled_hour_utc": HOUR, "direction": "arrival", "scheduled_movements": 2},
        {"scheduled_hour_utc": HOUR, "direction": "departure", "scheduled_movements": 1},
    ]


def test_unknown_origin_kept_in_daily_and_traffic():
    result = build_aggregations([movement("a", 5, departure_airport=None)])
    assert result["gold_daily_kpis"][0]["eligible_movements"] == 1
    assert result["gold_route_stats"] == []
    assert result["gold_hourly_traffic"][0]["scheduled_movements"] == 1


@pytest.mark.parametrize("change", [{"flight_id": "a"}, {"bronze_id": "a"}])
def test_duplicate(change):
    with pytest.raises(ValueError, match="dupliqué"):
        build_aggregations([movement("a", 5), movement("b", 6, **change)])


def test_empty_input():
    assert build_aggregations([]) == {
        "gold_daily_kpis": [],
        "gold_route_stats": [],
        "gold_hourly_traffic": [],
    }
