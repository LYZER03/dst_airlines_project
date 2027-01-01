"""Aucun appel à Airflow, au shell, à MongoDB ou aux fournisseurs."""

import os
import subprocess
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

from infra.airflow.runners.weather_runner import command, run

END = datetime(2026, 12, 28, 4, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[2]
ENV = {
    "DST_PROJECT_ROOT": str(ROOT),
    "DST_WEATHER_MODE": "execute",
    "DST_ENV": "production",
    "DST_PRODUCTION_ENABLED": "1",
}


class TestWeatherRunner(unittest.TestCase):
    def test_calendar(self):
        local = datetime.fromisoformat("2026-12-28T05:00:00+01:00")
        self.assertEqual(command(local), command(END))
        for value in (END.replace(tzinfo=None), END.replace(hour=3)):
            with self.assertRaises(ValueError):
                command(value)

    @patch.dict(os.environ, {}, clear=True)
    @patch("subprocess.run")
    def test_simulation(self, call):
        with self.assertLogs("infra.airflow.runners.weather_runner", level="INFO") as logs:
            run(END)
        self.assertIn("SIMULATION", logs.output[0])
        os.environ["DST_WEATHER_MODE"] = "invalid"
        with self.assertRaises(ValueError):
            run(END)
        call.assert_not_called()

    @patch("subprocess.run")
    def test_guards(self, call):
        for key, value in (
            ("DST_ENV", "test"),
            ("DST_PRODUCTION_ENABLED", "0"),
            ("DST_CHECK_ONLY", "1"),
            ("DST_PROJECT_ROOT", "relative"),
        ):
            with self.subTest(key=key), patch.dict(os.environ, {**ENV, key: value}, clear=True):
                with self.assertRaises((RuntimeError, ValueError)):
                    run(END)
        call.assert_not_called()

    @patch.dict(os.environ, ENV, clear=True)
    @patch("subprocess.run")
    def test_delegation(self, call):
        call.return_value = subprocess.CompletedProcess([], 0)
        run(END)
        call.assert_called_once_with(
            ["bash", "scripts/automation/daily_weather.sh", "--execute"], cwd=ROOT, check=False
        )

    @patch.dict(os.environ, ENV, clear=True)
    @patch("subprocess.run")
    def test_errors_without_retry(self, call):
        for status, error in [(75, RuntimeError), (1, subprocess.CalledProcessError)]:
            call.reset_mock()
            call.return_value = subprocess.CompletedProcess([], status)
            with self.assertRaises(error):
                run(END)
            call.assert_called_once()
