"""Contrôles hors ligne. Aucune clé, base ou requête réelle nécessaire."""
from datetime import date
from unittest import TestCase
from unittest.mock import Mock, patch

from pipelines.batch import backfill, ingestion_bronze as bronze
from pipelines.batch.extractors import airfrance_klm as af
from scripts.diagnostics import check_airfrance_klm as check, check_klm_pagination as pages
from shared import afklm_http as http
from shared.exceptions import NoDataError, OutOfRangeError
from shared.quota_manager import QuotaExceeded

DAY = "2026-06-26"


class DiagnosticsTests(TestCase):
    def setUp(self):
        self.quota = self.enterContext(patch.object(http, "get_quota")).return_value
        self.get = self.enterContext(patch.object(http.requests, "get"))
        self.get.return_value.status_code = 200
        self.get.return_value.json.return_value = {}
        self.get.return_value.links = {}
        self.enterContext(patch.object(af, "KLM_API_KEY", "test"))

    def test_arrival_and_departure(self):
        for direction, field in [("arrival", "destination"), ("departure", "origin")]:
            self.assertEqual(check.check_flights(DAY, direction), 200)
            self.assertIn(field, self.get.call_args.kwargs["params"])
        self.assertEqual(self.quota.reserve.call_count, 2)

    def test_pagination(self):
        pages.main()
        self.assertEqual(self.quota.reserve.call_count, 3)
        self.assertEqual(self.get.call_args_list[1].kwargs["params"]["pageNumber"], 1)

    def test_no_request_when_blocked(self):
        self.quota.reserve.side_effect = QuotaExceeded()
        with self.assertRaises(QuotaExceeded):
            check.check_flights(DAY, "arrival")
        self.get.assert_not_called()

    def test_http_429(self):
        self.get.return_value.status_code = 429
        with self.assertRaises(QuotaExceeded):
            http.afklm_get("https://example.invalid")
        self.get.assert_called_once()


class BronzeTests(TestCase):
    def setUp(self):
        self.collection = self.enterContext(patch.object(bronze, "get_mongo_db")).return_value[bronze.COLLECTION]
        self.write = self.enterContext(patch.object(bronze, "bulk_upsert"))
        self.write.return_value = {"inserted": 1, "modified": 0}
        self.tracker = Mock()
        self.extractor = Mock()
        self.extractor.fetch_day.return_value = [{"id": "AF1"}]
        self.collection.count_documents.return_value = 1

    def test_replay_checks_counts(self):
        self.tracker.start.return_value = None
        self.tracker.collection.find_one.return_value = {"status": "SUCCESS", "stored_records": 1}
        bronze.ingest_day(DAY, self.extractor, self.tracker)
        self.collection.count_documents.return_value = 0
        with self.assertRaises(RuntimeError):
            bronze.ingest_day(DAY, self.extractor, self.tracker)
        self.write.assert_not_called()
        self.extractor.fetch_day.assert_not_called()

    def test_stop_on_quota(self):
        self.extractor.fetch_day.side_effect = QuotaExceeded()
        with self.assertRaises(QuotaExceeded):
            bronze.ingest_day(DAY, self.extractor, self.tracker)
        self.tracker.fail.assert_called_once()
        self.tracker.start.assert_called_once()
        self.write.assert_not_called()

    def test_unavailable_then_success(self):
        self.extractor.fetch_day.side_effect = [NoDataError(), [{"id": "AF1"}]]
        bronze.ingest_day(DAY, self.extractor, self.tracker, force=True)
        self.tracker.fail.assert_called_once()
        self.assertTrue(self.tracker.start.call_args.kwargs["force"])
        self.assertEqual(self.write.call_args.kwargs["documents"][0]["direction"], "departure")
        self.tracker.success.assert_called_once()

    def test_plan_missing_direction(self):
        db = Mock()
        db.ingestion_logs.find.return_value = [
            {"target_date_str": DAY, "direction": "arrival", "status": "SUCCESS"}
        ]
        day = date.fromisoformat(DAY)
        self.assertEqual(backfill.plan(db, day, day, 1), [(DAY, ["departure"])])

    def test_simulation(self):
        with patch.object(backfill, "get_mongo_db") as db, patch.object(backfill, "get_quota") as quota, \
                patch("sys.argv", ["backfill", "--start-date", DAY, "--end-date", DAY]):
            db.return_value.ingestion_logs.find.return_value = []
            backfill.main()
            quota.assert_not_called()
        self.write.assert_not_called()
