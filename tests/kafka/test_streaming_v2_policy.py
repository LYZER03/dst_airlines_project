"""Matrice hors ligne des autorisations P7.9."""

import os
import unittest
from unittest.mock import patch

from shared.replay_policy import SIMULATED_VERSION, history_allowed, simulation_enabled

OPT_IN = {
    "DST_ENV": "test",
    "DST_PRODUCTION_ENABLED": "0",
    "DST_STREAMING_ALLOW_SIMULATED": "1",
}


class ReplayPolicyTests(unittest.TestCase):
    def test_require_every_setting(self):
        for key in OPT_IN:
            for value in (
                None,
                "",
                "production",
                "true",
                "1" if key != "DST_STREAMING_ALLOW_SIMULATED" else "0",
            ):
                env = OPT_IN.copy()
                if value is None:
                    del env[key]
                else:
                    env[key] = value
                with self.subTest(key=key, value=value), patch.dict(os.environ, env, clear=True):
                    self.assertFalse(simulation_enabled())
                    self.assertFalse(history_allowed(SIMULATED_VERSION, 60, "simulated"))
                    self.assertTrue(history_allowed("2026.1-h60-rolling", 60, "strict"))

    def test_exact_simulation_only(self):
        with patch.dict(os.environ, OPT_IN, clear=True):
            self.assertTrue(history_allowed(SIMULATED_VERSION, 60, "simulated"))
            self.assertFalse(history_allowed(SIMULATED_VERSION, 30, "simulated"))
            self.assertFalse(history_allowed(SIMULATED_VERSION, 60, "strict"))
            self.assertFalse(history_allowed("2026.1-h60-rolling", 60, "simulated"))
            for mode in ("strict", "simulated"):
                self.assertFalse(history_allowed(SIMULATED_VERSION + "0", 60, mode))
