from unittest.mock import MagicMock

import pytest
from bson import BSON

from pipelines.batch.silver import publish_2026 as pub

DAY = "2026-12-30"


@pytest.fixture
def db():
    db = MagicMock()
    db.name = pub.DATABASE
    db.client.address = pub.HOST
    db.bronze_schedules.distinct.return_value = [DAY]
    db.bronze_schedules.find.return_value = [
        dict(pub.AF, _id=i, flight_id=str(i), direction=d, target_date_str=DAY)
        for i, d in enumerate(("arrival", "departure"))
    ]
    db.ingestion_logs.find.return_value = [{"status": "SUCCESS", "stored_records": 1}]
    db.list_collection_names.return_value = ["silver_flights"]
    stage = db.create_collection.return_value
    rows = []
    stage.distinct.return_value = [DAY]
    stage.find.return_value = rows
    stage.count_documents.side_effect = lambda _: len(rows)
    stage.insert_many.side_effect = lambda batch: rows.extend(
        BSON.encode(row).decode() for row in batch
    )
    db.__getitem__.return_value = stage
    return db


def test_preview_is_read_only(db):
    result = pub.run(db)
    assert result["status"] == "DRY_RUN"
    assert result["movements"] == 2
    db.create_collection.assert_not_called()
    db.drop_collection.assert_not_called()


def test_publish_and_replay(db):
    digest = pub.run(db)["sha256"]
    assert pub.run(db, digest)["status"] == "PUBLISHED"
    stage = db.create_collection.return_value
    stage.rename.assert_called_once_with("silver_movements", dropTarget=False)
    db.list_collection_names.return_value.append("silver_movements")
    assert pub.run(db, digest)["status"] == "UNCHANGED"
    stage.insert_many.assert_called_once()
    db.drop_collection.assert_not_called()


def test_refuse_wrong_target(db):
    db.client.address = ("127.0.0.1", 27018)
    with pytest.raises(ValueError):
        pub.run(db)
    db.create_collection.assert_not_called()


def test_stale_plan(db):
    with pytest.raises(ValueError):
        pub.run(db, "invalid")
    db.create_collection.assert_not_called()


def test_existing_conflict_preserved(db):
    digest = pub.run(db)["sha256"]
    db.list_collection_names.return_value.append("silver_movements")
    with pytest.raises(ValueError):
        pub.run(db, digest)
    db.create_collection.assert_not_called()
    db.drop_collection.assert_not_called()


def test_failed_validation_cleans_only_staging(db):
    digest = pub.run(db)["sha256"]
    stage = db.create_collection.return_value
    stage.count_documents.side_effect = None
    stage.count_documents.return_value = 1
    with pytest.raises(ValueError):
        pub.run(db, digest)
    stage.rename.assert_not_called()
    name = db.create_collection.call_args.args[0]
    assert name.startswith("silver_staging_")
    db.drop_collection.assert_called_once_with(name)


def test_duplicate_across_days(db, monkeypatch):
    db.bronze_schedules.distinct.return_value = ["2026-12-29", DAY]
    row = dict(opensky={"bronze_id": 1}, is_eligible=True, is_delayed=0)
    monkeypatch.setattr(pub, "prepare", lambda *args: [row])
    with pytest.raises(ValueError, match="OpenSky"):
        pub.run(db)


def test_bronze_changes_during_load(db):
    digest = pub.run(db)["sha256"]
    docs = db.bronze_schedules.find.return_value
    db.bronze_schedules.find.side_effect = [docs, [dict(doc, _id=doc["_id"] + 5) for doc in docs]]
    with pytest.raises(ValueError, match="modifiées"):
        pub.run(db, digest)
    db.create_collection.return_value.rename.assert_not_called()
    db.drop_collection.assert_called_once()
