import hashlib
from datetime import UTC, date, datetime
from unittest.mock import Mock, patch

import pytest

from infra.airflow.opensky_audit import audit, check_pair
from infra.airflow.runners.opensky_runner import run

END = datetime(2026, 12, 28, 10, tzinfo=UTC)
DAY = "2026-12-27"
NAME = f"LFPG_{DAY}_arrival_{'a' * 32}.json"


@pytest.fixture
def db(tmp_path):
    db = Mock()
    digest = hashlib.sha256(b"example").hexdigest()
    (tmp_path / "processed").mkdir()
    (tmp_path / "processed" / NAME).write_bytes(b"example")
    db.ingestion_logs.find.return_value = [{"status": "SUCCESS", "stored_records": 1}]
    db.opensky_imports.find.return_value = [
        {
            "_id": digest,
            "file_sha256": digest,
            "unique_records": 1,
            "observation_ids": ["one"],
            "filename": NAME,
        }
    ]
    db.bronze_opensky.find.return_value = [{"_id": "one", "file_sha256": digest}]
    return db


def test_simulate(monkeypatch):
    monkeypatch.delenv("DST_OPENSKY_AUDIT_MODE", raising=False)
    with patch("subprocess.run") as execute:
        run(END)
        monkeypatch.setenv("DST_OPENSKY_AUDIT_MODE", "execute")
        with pytest.raises(ValueError):
            run(END)
        execute.assert_not_called()


def test_audit_runner(monkeypatch, tmp_path):
    monkeypatch.setenv("DST_OPENSKY_AUDIT_MODE", "audit")
    monkeypatch.setenv("DST_PROJECT_ROOT", str(tmp_path))
    with patch("subprocess.run") as execute:
        run(END)
        assert execute.call_args.args[0][-2:] == ["infra.airflow.opensky_audit", "2026-12-28"]
        assert execute.call_args.kwargs["check"] is True


def test_archive(db, tmp_path):
    assert check_pair(db, tmp_path, DAY, "arrival") == "ok"
    (tmp_path / "processed" / NAME).write_bytes(b"changed")
    assert check_pair(db, tmp_path, DAY, "arrival") == "archive_divergente"


def test_pending(db, tmp_path):
    (tmp_path / "pending").mkdir()
    (tmp_path / "pending" / NAME).touch()
    assert check_pair(db, tmp_path, DAY, "arrival") == "reprise_en_attente"


def test_identity(db, tmp_path):
    db.bronze_opensky.find.return_value[0]["_id"] = "other"
    assert check_pair(db, tmp_path, DAY, "arrival") == "identites_divergentes"


def test_duplicate(db, tmp_path):
    db.opensky_imports.find.return_value *= 2
    assert check_pair(db, tmp_path, DAY, "arrival") == "doublon"


def test_missing_departure(db, tmp_path):
    db.bronze_schedules.distinct.return_value = [DAY, "2026-12-28"]
    db.ingestion_logs.find.side_effect = [db.ingestion_logs.find.return_value, []]
    assert audit(db, tmp_path, END.date()) == 1
    assert [c.args[0]["direction"] for c in db.ingestion_logs.find.call_args_list] == [
        "arrival",
        "departure",
    ]


def test_empty(db, tmp_path):
    db.bronze_schedules.distinct.return_value = [DAY]
    with pytest.raises(ValueError):
        audit(db, tmp_path, date.fromisoformat(DAY))
