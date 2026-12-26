import os
from unittest.mock import patch
import json
import unittest

from shared import config


class ArchitectureTests(unittest.TestCase):
    def test_artifacts(self):
        self.assertEqual(config.CLASSIFIER_PATH.parent, config.META_PATH.parent)
        for path in (config.META_PATH, config.METRICS_PATH):
            self.assertTrue(path.is_absolute())
            self.assertTrue(json.loads(path.read_text(encoding="utf-8")))

    def test_interfaces(self):
        self.assertTrue((config.ROOT / "apps/dashboard/assets/theme.css").is_file())
        package = config.ROOT / "apps/web/package.json"
        self.assertIn("next", json.loads(package.read_text())["dependencies"])

    def test_routes(self):
        for service, expected in {
            "prediction": {"/", "/health", "/predict"},
            "backend": {
                "/",
                "/health",
                "/login",
                "/users/me",
                "/admin/logs",
                "/flights/alerts",
                "/stats/overview",
                "/flights/historical",
                "/predictions/live",
                "/predictions/stats",
                "/weather/latest",
            },
        }.items():
            with patch.dict(os.environ, {"JWT_SECRET": "offline-only" * 4}):
                from importlib import import_module

                app = import_module(f"services.{service}.main").app
                self.assertEqual(expected, set(app.openapi()["paths"]))

    def test_pipeline_imports(self):
        from pipelines.batch import build_gold, transform_silver
        from pipelines.streaming import consumer, producer

        for module in (build_gold, transform_silver, consumer, producer):
            self.assertTrue(callable(module.main))
