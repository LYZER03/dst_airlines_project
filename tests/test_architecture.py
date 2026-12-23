import ast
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
            path = config.ROOT / "services" / service / "main.py"
            tree = ast.parse(path.read_text(encoding="utf-8"))
            routes = {
                node.args[0].value
                for node in ast.walk(tree)
                if isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "app"
                and node.func.attr in {"get", "post"}
            }
            self.assertLessEqual(expected, routes)

    def test_pipeline_imports(self):
        from pipelines.batch import build_gold, transform_silver
        from pipelines.streaming import consumer, producer

        for module in (build_gold, transform_silver, consumer, producer):
            self.assertTrue(callable(module.main))
