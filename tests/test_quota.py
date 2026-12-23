from datetime import datetime, timezone
from unittest.mock import Mock, patch

import pytest

from shared.quota_manager import QuotaExceeded, QuotaManager


def test_window_expires_at_24_hours():
    collection = Mock()
    manager = QuotaManager(collection, "test", budget=1, limit=1)
    collection.update_one.reset_mock()
    now = datetime(2026, 1, 2, tzinfo=timezone.utc)
    collection.find_one.return_value = {"version": 1, "calls": [now.timestamp() - 86399]}
    with patch("shared.quota_manager.datetime") as clock:
        clock.now.return_value = now
        with pytest.raises(QuotaExceeded):
            manager.reserve()
        collection.update_one.assert_not_called()
        collection.find_one.return_value["calls"] = [now.timestamp() - 86400]
        collection.update_one.return_value.modified_count = 1
        assert manager.reserve() == 0
        assert collection.update_one.call_args.args[1]["$set"]["calls"] == [now.timestamp()]


def test_conflicting_reservation_rechecks_budget():
    collection = Mock()
    manager = QuotaManager(collection, "test", budget=1, limit=1)
    collection.find_one.side_effect = [
        {"version": 1, "calls": []},
        {"version": 2, "calls": [datetime.now(timezone.utc).timestamp()]},
    ]
    collection.update_one.return_value.modified_count = 0
    with pytest.raises(QuotaExceeded):
        manager.reserve()
    assert collection.find_one.call_count == 2
