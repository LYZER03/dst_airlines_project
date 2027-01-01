import os
from datetime import UTC, datetime
from unittest.mock import patch

import pytest

from infra.airflow import gold_job
from infra.airflow.runners import gold_runner


@pytest.fixture
def config(tmp_path):
    path = tmp_path / "p1.json"
    path.write_text('{"2026-07-14":{"arrival":3,"departure":2}}', encoding="utf-8")
    env = {
        "DST_ENV": "test",
        "DST_GOLD_MODE": "validate-test",
        "DST_PROJECT_ROOT": str(tmp_path),
        "DST_SILVER_REFERENCE": str(path),
        "DST_GOLD_HORIZON_MINUTES": "60",
    }
    with patch.dict(os.environ, env, clear=True):
        yield path


def test_default():
    with patch.dict(os.environ, {}, clear=True), patch("subprocess.run") as call:
        gold_runner.run()
        call.assert_not_called()


@pytest.mark.parametrize(
    "key,value",
    [
        ("DST_ENV", "production"),
        ("DST_GOLD_MODE", "execute"),
        ("DST_PRODUCTION_ENABLED", "1"),
        ("DST_GOLD_HORIZON_MINUTES", ""),
        ("DST_GOLD_HORIZON_MINUTES", "-1"),
        ("DST_GOLD_HISTORY_CUTOFF", "2026-07-14T05:30"),
        ("DST_SILVER_REFERENCE", "relative.json"),
    ],
)
def test_guards(config, key, value):
    os.environ[key] = value
    with patch("subprocess.run") as call, pytest.raises(ValueError):
        gold_runner.run()
    call.assert_not_called()


def test_zero_horizon_and_utc(config):
    os.environ.update(
        DST_GOLD_HORIZON_MINUTES="0", DST_GOLD_HISTORY_CUTOFF="2026-07-14T01:00+02:00"
    )
    assert gold_runner.settings() == (config, 0, datetime(2026, 7, 13, 23, tzinfo=UTC), False)


def test_port(config):
    os.environ["DST_GOLD_MODE"] = "execute-test"
    for value in ("", "0", "65536", "abc"):
        os.environ["DST_GOLD_TEST_PORT"] = value
        with pytest.raises(ValueError):
            gold_runner.settings()


def test_worker_environment(config):
    os.environ.update(DST_GOLD_TEST_PORT="5433", PGHOST="ignored", PGUSER="test")
    with patch("subprocess.run") as call:
        gold_runner.run()
        assert "PGUSER" not in call.call_args.kwargs["env"]
        assert "DST_GOLD_TEST_PORT" not in call.call_args.kwargs["env"]
        os.environ["DST_GOLD_MODE"] = "execute-test"
        gold_runner.run()
        env = call.call_args.kwargs["env"]
        assert "PGHOST" not in env
        assert env["DST_GOLD_TEST_PORT"] == "5433"
        assert call.call_args.kwargs["check"] is True


def test_changed_reference(config):
    with (
        patch.object(gold_job, "MongoClient"),
        patch.object(
            gold_job, "build_reference", return_value={"2026-07-14": {"arrival": 3, "departure": 3}}
        ),
        patch.object(gold_job, "build_gold") as build,
    ):
        with pytest.raises(ValueError, match="bilan P1"):
            gold_job.process()
        build.assert_not_called()


@pytest.mark.parametrize("write", [False, True])
def test_pipeline(config, write):
    if write:
        os.environ.update(DST_GOLD_MODE="execute-test", DST_GOLD_TEST_PORT="5433")
    expected = {"2026-07-14": {"arrival": 3, "departure": 2}}
    with (
        patch.object(gold_job, "MongoClient") as mongo,
        patch.object(gold_job, "build_reference", return_value=expected),
        patch.object(gold_job, "build_gold") as build,
    ):
        gold_job.process()
        mongo.assert_called_once_with(
            "mongodb://127.0.0.1:27018/?directConnection=true",
            serverSelectionTimeoutMS=5000,
            tz_aware=True,
        )
        build.assert_called_once_with(
            expected,
            horizon_minutes=60,
            history_cutoff_utc=None,
            execute_test=write,
            simulated_lag_minutes=None,
        )
