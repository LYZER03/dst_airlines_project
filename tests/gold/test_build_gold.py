"""Orchestration Gold avec données synthétiques et connexions simulées."""

from datetime import UTC, date, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from pipelines.batch.gold import build_gold as pipeline

COUNTS = {"arrival": 1, "departure": 1}
DAYS = {"2026-12-23": COUNTS, "2026-12-21": COUNTS}


def _day(db, day, *, expected_counts):
    assert expected_counts == COUNTS
    planned = datetime.fromisoformat(day).replace(hour=10, tzinfo=UTC)
    return [
        {
            "target_date": date.fromisoformat(day),
            "source": "airfrance_klm",
            "airport": "CDG",
            "direction": side,
            "flight_id": side,
            "bronze_id": day + side,
            "departure_airport": "FIH" if side == "arrival" else "CDG",
            "arrival_airport": "CDG" if side == "arrival" else "MAD",
            "scheduled_utc": planned,
            "actual_utc": planned + timedelta(minutes=16),
            "silver_processed_at": planned + timedelta(hours=2),
            "is_eligible": True,
            "exclusion_reason": None,
            "delay_minutes": 16,
            "transform_version": "2026.2",
            "weather_status": "missing",
            "opensky": {"match_status": "import_missing", "bronze_id": None},
        }
        for side in COUNTS
    ]


@pytest.fixture
def isolated(monkeypatch):
    mongo = MagicMock()
    pg = MagicMock()
    extract = MagicMock(side_effect=_day)
    monkeypatch.setattr(pipeline, "MongoClient", mongo)
    monkeypatch.setattr(pipeline, "_connect_test", pg)
    monkeypatch.setattr(pipeline, "extract_day", extract)
    return mongo, pg, extract


def test_full_dry_run(isolated):
    mongo, pg, extract = isolated
    result = pipeline.build_gold(DAYS, horizon_minutes=60)
    assert result["mode"] == "dry_run"
    assert result["quality"]["movements"] == 4
    assert result["quality"]["with_history"] == 2
    assert result["aggregate_counts"]["gold_daily_kpis"] == 4
    assert [call.args[1] for call in extract.call_args_list] == sorted(DAYS)
    mongo.return_value.__exit__.assert_called_once()
    pg.assert_not_called()


def test_extraction_failure_stops_before_postgres(isolated):
    mongo, pg, extract = isolated
    extract.side_effect = ValueError("Écart Silver")
    with pytest.raises(ValueError, match="Silver"):
        pipeline.build_gold(DAYS, horizon_minutes=30, execute_test=True)
    mongo.return_value.__exit__.assert_called_once()
    pg.assert_not_called()


def test_close_test_connection_on_failure(isolated, monkeypatch):
    _, pg, _ = isolated
    loader = MagicMock(side_effect=ValueError("Chargement refusé"))
    monkeypatch.setattr(pipeline, "load_gold", loader)
    with pytest.raises(ValueError, match="refusé"):
        pipeline.build_gold(DAYS, horizon_minutes=30, execute_test=True)
    assert loader.call_args.kwargs["execute"] is True
    assert loader.call_args.kwargs["connection"] is pg.return_value
    pg.return_value.close.assert_called_once()


@pytest.mark.parametrize(
    "content",
    [
        "{}",
        '{"2026-12-21": {"arrival": 1}}',
        '{"2026-12-21": {"arrival": 1, "arrival": 2, "departure": 1}}',
        '{"2026-12-21": {"arrival": 0, "departure": 1}}',
    ],
)
def test_invalid_reference_before_connection(isolated, tmp_path, content):
    path = tmp_path / "p1.json"
    path.write_text(content, encoding="utf-8")
    assert pipeline.main(["--bilan-p1", str(path), "--horizon-minutes", "60"]) == 1
    isolated[0].assert_not_called()
    isolated[1].assert_not_called()


def test_no_naive_cutoff(isolated):
    with pytest.raises(ValueError, match="fuseau"):
        pipeline.build_gold(DAYS, horizon_minutes=60, history_cutoff_utc=datetime(2026, 12, 21))
    isolated[0].assert_not_called()


def test_horizon_required(isolated):
    with pytest.raises(SystemExit) as exc:
        pipeline.main(["--bilan-p1", "p1.json"])
    assert exc.value.code == 2
    isolated[0].assert_not_called()
