"""Contrôles hors ligne. Aucune clé, base ou requête réelle nécessaire."""

from datetime import date
from unittest import TestCase
from unittest.mock import Mock, patch

from pipelines.batch import backfill, ingestion_bronze as bronze
from pipelines.batch.bronze import airfrance_klm as af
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
        self.collection = self.enterContext(patch.object(bronze, "get_mongo_db")).return_value[
            bronze.COLLECTION
        ]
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
        with (
            patch.object(backfill, "get_mongo_db") as db,
            patch.object(backfill, "get_quota") as quota,
            patch("sys.argv", ["backfill", "--start-date", DAY, "--end-date", DAY]),
        ):
            db.return_value.ingestion_logs.find.return_value = []
            backfill.main()
            quota.assert_not_called()
        self.write.assert_not_called()

    def test_only_planned_direction(self):
        bronze.ingest_day(DAY, self.extractor, self.tracker, directions=["departure"])
        self.extractor.fetch_day.assert_called_once_with(day=DAY, direction="departure")
        self.tracker.start.assert_called_once()

    def test_terminal_status(self):
        self.extractor.fetch_day.side_effect = OutOfRangeError()
        bronze.ingest_day(DAY, self.extractor, self.tracker)
        self.assertEqual(self.tracker.fail.call_count, 2)
        self.write.assert_not_called()

    def test_backfill_forwards_plan_and_stops_before_budget(self):
        self.enterContext(patch.object(backfill, "IngestionTracker"))
        self.enterContext(patch.object(backfill, "AirFranceKLM"))
        self.enterContext(patch.object(backfill, "create_unique_index"))
        ingest = self.enterContext(patch.object(backfill, "ingest_day"))
        quota = Mock()
        quota.get_usage.return_value = {"remaining": backfill.estimate_calls(["departure"])}
        jobs = [(DAY, ["departure"]), ("2026-06-27", ["arrival", "departure"])]
        with patch.object(backfill.time, "sleep") as sleep:
            self.assertEqual(backfill.execute_jobs(jobs, quota), 75)
        self.assertEqual(sum(c.args[0] for c in sleep.call_args_list), 300)
        ingest.assert_called_once()
        self.assertEqual(ingest.call_args.kwargs["directions"], ["departure"])

    def test_wait_then_resume_without_replaying_first_day(self):
        self.enterContext(patch.object(backfill, "IngestionTracker"))
        self.enterContext(patch.object(backfill, "AirFranceKLM"))
        self.enterContext(patch.object(backfill, "create_unique_index"))
        ingest = self.enterContext(patch.object(backfill, "ingest_day"))
        quota = Mock()
        quota.get_usage.side_effect = [{"remaining": n} for n in (8, 7, 8, 0)]
        jobs = [(day, ["arrival", "departure"]) for day in ("2026-08-07", "2026-08-08")]
        with patch.object(backfill.time, "sleep") as sleep:
            self.assertEqual(backfill.execute_jobs(jobs, quota), 0)
        sleep.assert_called_once_with(5)
        self.assertEqual([c.kwargs["day"] for c in ingest.call_args_list], [j[0] for j in jobs])

    def test_wait_limit_shared_between_days(self):
        self.enterContext(patch.object(backfill, "IngestionTracker"))
        self.enterContext(patch.object(backfill, "AirFranceKLM"))
        self.enterContext(patch.object(backfill, "create_unique_index"))
        ingest = self.enterContext(patch.object(backfill, "ingest_day"))
        quota = Mock()
        quota.get_usage.side_effect = [{"remaining": n} for n in (7, 8, 0, 0)]
        jobs = [(day, ["arrival", "departure"]) for day in ("2026-08-07", "2026-08-08")]
        with (
            patch.object(backfill, "MAX_QUOTA_WAIT_SECONDS", 7),
            patch.object(backfill.time, "sleep") as sleep,
        ):
            self.assertEqual(backfill.execute_jobs(jobs, quota), 75)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [5, 2])
        ingest.assert_called_once()

    def test_restore_budget_after_failure(self):
        self.enterContext(patch.object(backfill, "get_mongo_db"))
        self.enterContext(patch.object(backfill, "plan", return_value=[(DAY, ["arrival"])]))
        self.enterContext(
            patch("sys.argv", ["backfill", "--start-date", DAY, "--end-date", DAY, "--execute"])
        )
        quota = self.enterContext(patch.object(backfill, "get_quota")).return_value
        quota.budget = 88
        with patch.object(backfill, "execute_jobs", side_effect=QuotaExceeded()):
            with self.assertRaises(QuotaExceeded):
                backfill.main()
        self.assertEqual(quota.budget, 88)


class ExtractorTests(TestCase):
    def setUp(self):
        self.enterContext(patch.object(af, "KLM_API_KEY", "test"))
        self.client = af.AirFranceKLM()
        self.client._get = Mock()

    def page(self, number, flight_id):
        return {
            "page": {"fullCount": 2, "totalPages": 2, "pageCount": 1, "pageNumber": number},
            "operationalFlights": [{"id": flight_id}],
        }

    def test_all_pages(self):
        self.client._get.side_effect = [self.page(0, "A"), self.page(1, "B")]
        result = self.client.fetch_day(DAY, "departure")
        self.assertEqual(result, [{"id": "A"}, {"id": "B"}])
        self.assertEqual(self.client._get.call_args.args[0]["pageNumber"], 1)

    def test_duplicate_rejected(self):
        self.client._get.side_effect = [self.page(0, "A"), self.page(1, "A")]
        with self.assertRaisesRegex(ValueError, "dupliqué"):
            self.client.fetch_day(DAY, "arrival")


class RequestTests(TestCase):
    def setUp(self):
        self.enterContext(patch.object(af, "KLM_API_KEY", "fake-key"))
        self.enterContext(patch.object(af, "API_MAX_RETRIES", 1))
        self.get = self.enterContext(patch.object(af, "afklm_get"))
        self.sleep = self.enterContext(patch.object(af.time, "sleep"))
        self.client = af.AirFranceKLM()

    def test_only_first_page_can_mean_no_flights(self):
        response = self.get.return_value
        response.status_code = 404
        response.json.return_value = {"errors": [{"name": "FLIGHT NOT FOUND"}]}
        with self.assertRaises(NoDataError):
            self.client._get({"pageNumber": 0})
        with self.assertRaisesRegex(RuntimeError, "HTTP 404"):
            self.client._get({"pageNumber": 1})
        self.sleep.assert_not_called()

    def test_date_out_of_range(self):
        self.get.return_value.status_code = 416
        self.get.return_value.json.return_value = {"errors": [{"name": "INVALID RANGE"}]}
        with self.assertRaises(OutOfRangeError):
            self.client._get({})

    def test_retry_then_mask_key(self):
        self.get.return_value.status_code = 503
        self.get.return_value.json.return_value = {"errors": [{"description": "clé fake-key"}]}
        with self.assertRaises(RuntimeError) as error:
            self.client._get({})
        self.assertEqual(str(error.exception), "HTTP 503 | clé ***")
        self.sleep.assert_called_once_with(2)
        self.assertEqual(self.get.call_count, 2)

    def test_invalid_json(self):
        self.get.return_value.status_code = 400
        self.get.return_value.json.side_effect = ValueError()
        with self.assertRaisesRegex(RuntimeError, "HTTP 400 .*non exploitable"):
            self.client._get({})
