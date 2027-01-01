import os
from datetime import UTC, datetime
from unittest.mock import MagicMock, patch

import pytest

from infra.airflow import silver_job as job
from infra.airflow.runners.silver_runner import run
from pipelines.batch.silver.flights import KEY

DAY = "2026-07-14"


@pytest.fixture
def db():
    db = MagicMock()
    db.name = "dst_silver_test"
    db.client.address = ("127.0.0.1", 27018)
    db.bronze_schedules.distinct.return_value = [DAY]
    db[job.COLLECTION].distinct.return_value = []
    db[job.COLLECTION].find.return_value = []
    return db


def movement(day=DAY):
    return {
        **dict.fromkeys(KEY, "test"),
        "target_date_str": day,
        "bronze_id": "id",
        "opensky": {"bronze_id": "sky"},
    }


def test_default_and_guards():
    with patch.dict(os.environ, {}, clear=True), patch("subprocess.run") as call:
        run()
        os.environ.update(DST_SILVER_MODE="execute-test", DST_ENV="production")
        with pytest.raises(ValueError):
            run()
        os.environ.update(DST_ENV="test", DST_PRODUCTION_ENABLED="1")
        with pytest.raises(ValueError):
            run()
        call.assert_not_called()


def test_worker(tmp_path):
    env = dict(
        DST_ENV="test",
        DST_SILVER_MODE="execute-test",
        DST_PROJECT_ROOT=str(tmp_path),
        DST_SILVER_REFERENCE=str(tmp_path / "report.json"),
    )
    with patch.dict(os.environ, env, clear=True), patch("subprocess.run") as call:
        run()
        assert call.call_args.args[0][-2:] == [
            "infra.airflow.silver_job",
            env["DST_SILVER_REFERENCE"],
        ]
        assert call.call_args.kwargs["check"] is True


def test_wrong_port(db, tmp_path):
    db.client.address = ("127.0.0.1", 27017)
    with pytest.raises(ValueError):
        job.process(db, tmp_path / "ref.json")
    db.bronze_schedules.distinct.assert_not_called()


def test_protect_report(db, tmp_path):
    output = tmp_path / "ref.json"
    output.touch()
    with pytest.raises(FileExistsError):
        job.process(db, output)
    db.bronze_schedules.distinct.assert_not_called()


def test_preflight_all_days(db, tmp_path):
    db.bronze_schedules.distinct.return_value = [DAY, "2026-07-16"]
    with (
        patch.object(job, "prepare", side_effect=[[movement()], ValueError("incomplet")]),
        patch.object(job, "persist_test") as save,
    ):
        with pytest.raises(ValueError, match="incomplet"):
            job.process(db, tmp_path / "ref.json")
        save.assert_not_called()


def test_duplicate_observation(db, tmp_path):
    db.bronze_schedules.distinct.return_value = [DAY, "2026-07-16"]
    with (
        patch.object(job, "prepare", side_effect=lambda _, d: [movement(d)]),
        patch.object(job, "persist_test") as save,
    ):
        with pytest.raises(ValueError, match="OpenSky"):
            job.process(db, tmp_path / "ref.json")
        save.assert_not_called()


def test_new_day(db, tmp_path):
    output = tmp_path / "ref.json"
    rows = [movement()]
    with (
        patch.object(job, "prepare", return_value=rows),
        patch.object(job, "persist_test") as save,
        patch.object(job, "export_reference") as export,
    ):
        job.process(db, output)
        save.assert_called_once_with(db, rows)
        export.assert_called_once_with(db, output)


def test_same_day_then_divergence(db, tmp_path):
    stored = {**movement(), "_id": "mongo", "processed_at": datetime.now(UTC)}
    db[job.COLLECTION].find.return_value = [stored]
    with (
        patch.object(job, "prepare", return_value=[movement()]),
        patch.object(job, "persist_test") as save,
        patch.object(job, "export_reference") as export,
    ):
        job.process(db, tmp_path / "ref.json")
        stored["extra"] = "unexpected"
        with pytest.raises(ValueError, match="divergent"):
            job.process(db, tmp_path / "ref.json")
        save.assert_not_called()
        export.assert_called_once()
