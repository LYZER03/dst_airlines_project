import os
import subprocess
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from infra.airflow.runners.afklm_runner import command, run

END = datetime.fromisoformat("2026-12-24T02:00:00+00:00")

ENV = {
    "DST_PROJECT_ROOT": str(Path(__file__).resolve().parents[2]),
    "DST_AFKLM_DAILY_MODE": "execute",
    "DST_ENV": "production",
    "DST_PRODUCTION_ENABLED": "1",
}


class TestRunner(unittest.TestCase):
    def test_calendar(self):
        self.assertEqual(command("daily", END), ["ingestion_bronze", "--date", "2026-12-23"])
        self.assertEqual(
            command("backfill", END),
            [
                "backfill",
                "--start-date",
                "2026-06-25",
                "--end-date",
                "2026-12-22",
                "--limit",
                "8",
                "--execute",
            ],
        )
        local = datetime.fromisoformat("2027-01-02T00:30:00+01:00")
        self.assertEqual(command("daily", local)[-1], "2026-12-31")

    def test_reject_invalid(self):
        for job, end in [
            ("daily", END.replace(day=23)),
            ("daily", datetime(2027, 1, 1)),
            ("other", END),
        ]:
            with self.assertRaises(ValueError):
                command(job, end)

    @patch.dict(os.environ, {}, clear=True)
    @patch("subprocess.run")
    def test_simulation(self, call):
        run("daily", END)
        run("backfill", END)
        os.environ["DST_AFKLM_DAILY_MODE"] = "typo"
        with self.assertRaises(ValueError):
            run("daily", END)
        call.assert_not_called()

    @patch("subprocess.run")
    def test_execution_guards(self, call):
        for job in ("daily", "backfill"):
            for key, value in (
                ("DST_ENV", "test"),
                ("DST_PRODUCTION_ENABLED", "0"),
                ("DST_CHECK_ONLY", "1"),
                ("DST_PROJECT_ROOT", "relative"),
            ):
                env = {**ENV, "DST_AFKLM_BACKFILL_MODE": "execute", key: value}
                with self.subTest(job=job, key=key), patch.dict(os.environ, env, clear=True):
                    with self.assertRaises((ValueError, RuntimeError)):
                        run(job, END)
        call.assert_not_called()

    @patch.dict(os.environ, ENV, clear=True)
    @patch("subprocess.run")
    def test_execution(self, call):
        run("backfill", END)
        call.assert_not_called()
        call.return_value = subprocess.CompletedProcess([], 0)
        run("daily", END)
        self.assertEqual(
            call.call_args.args[0], ["bash", "scripts/automation/run.sh", *command("daily", END)]
        )
        for status, error in [(75, RuntimeError), (1, subprocess.CalledProcessError)]:
            call.return_value = subprocess.CompletedProcess([], status)
            with self.assertRaises(error):
                run("daily", END)
