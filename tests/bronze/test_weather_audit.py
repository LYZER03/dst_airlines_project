from unittest import TestCase
from unittest.mock import Mock

from scripts.diagnostics.audit_bronze_weather import audit


class WeatherAuditTests(TestCase):
    def test_repeat_without_airport_and_different_units(self):
        db = Mock(spec=["find", "index_information"])
        raw = {"hourly": {"time": ["2025-01-01T00:00"]}, "hourly_units": {"wind": "km/h"}}
        doc = {"_id": 1, "target_date_str": "2025-01-01", "raw_data": raw}
        db.find.return_value = [
            doc,
            {**doc, "_id": 2, "raw_data": {**raw, "hourly_units": {"wind": "m/s"}}},
            {"_id": 3},
        ]
        result = audit(db)
        self.assertEqual(result["distinct_dates"], 1)
        self.assertEqual(result["missing_dates"], 1)
        self.assertEqual(result["hours_per_document"], {1: 2, 0: 1})
        self.assertEqual(result["repeated_keys"][0]["count"], 2)
        self.assertEqual(
            result["repeated_dates"][1]["equal_to_reference"],
            {"hourly": True, "hourly_units": False},
        )
        db.index_information.assert_called_once()
