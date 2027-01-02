import hashlib
import json
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest

from pipelines.batch import ingestion_opensky as importer
from pipelines.batch import opensky_sync as server
from scripts.automation import opensky_windows as pc

NOW = datetime(2026, 7, 15, tzinfo=UTC)
DAY = "2026-07-14"
NAME = f"LFPG_{DAY}_arrival_{'a' * 32}.json"
TASK = [DAY, "arrival", "missing"]


def document():
    start = int(datetime(2026, 7, 14, tzinfo=UTC).timestamp())
    return {
        **server.SKY,
        "direction": "arrival",
        "target_date_str": DAY,
        "params": {"airport": "LFPG", "begin": start, "end": start + 86399},
        "extracted_at": NOW.isoformat(),
        "raw_data": [
            {
                "icao24": "abcdef",
                "firstSeen": start,
                "lastSeen": start + 45,
                "estArrivalAirport": "LFPG",
            }
        ],
    }


@pytest.fixture
def offline(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.setattr(pc, "ROOT", tmp_path)
    monkeypatch.setattr(pc, "fetch_day", Mock(return_value=document()))
    monkeypatch.setattr(pc, "transfer", Mock())
    monkeypatch.setattr(pc.time, "sleep", Mock())
    return tmp_path


def test_plan_partial_and_order(offline):
    db = Mock()
    db.bronze_schedules.distinct.return_value = ["2026-07-11", DAY, "2026-07-15"]
    pair = {"target_date_str": DAY, "direction": "arrival"}
    db.bronze_opensky.find.return_value = [{**pair, "_id": "a"}]
    db.opensky_imports.find.return_value = [{**pair, "observation_ids": ["a"], "unique_records": 1}]
    db.ingestion_logs.find.return_value = [{**pair, "status": "SUCCESS", "stored_records": 1}]
    assert server.plan(db, NOW) == [
        [DAY, "departure", "missing"],
        ["2026-07-11", "arrival", "missing"],
        ["2026-07-11", "departure", "missing"],
    ]
    db.bronze_opensky.find.return_value = []
    assert server.plan(db, NOW)[0] == [DAY, "arrival", "repair"]


def test_running_and_conflicts():
    log = {"status": "RUNNING", "started_at": NOW}
    assert server.state(log, [], set(), NOW) == "busy"
    assert server.state(log, [], set(), NOW + timedelta(hours=1)) == "missing"
    assert server.state(None, [{}, {}], set(), NOW) == "conflict"
    assert server.state(None, [], {"x"}, NOW) == "repair"


def test_preview_and_no_work(offline):
    assert pc.sync([TASK], offline) == 0
    assert pc.sync([], offline, True) == 0
    pc.fetch_day.assert_not_called()
    pc.transfer.assert_not_called()
    assert not list(offline.iterdir())


def test_retry_transfer_without_api(offline):
    pc.transfer.side_effect = TimeoutError
    with pytest.raises(TimeoutError):
        pc.sync([TASK], offline, True)
    pc.transfer.side_effect = None
    assert pc.sync([TASK], offline, True) == 0
    pc.fetch_day.assert_called_once()
    assert pc.transfer.call_count == 2


def test_no_blind_repair(offline):
    assert pc.sync([[DAY, "arrival", "repair"]], offline, True) == 1
    pc.fetch_day.assert_not_called()
    pc.transfer.assert_not_called()


def test_not_available_then_backfill(offline):
    pc.fetch_day.side_effect = [pc.FlightError("404", 404), document()]
    assert pc.sync([[DAY, "departure", "missing"], TASK], offline, True) == 1
    pc.transfer.assert_called_once()


@pytest.mark.parametrize("status", [401, 403, 429])
def test_stop(offline, status):
    pc.fetch_day.side_effect = pc.FlightError("stop", status, 90)
    with pytest.raises(pc.FlightError):
        pc.sync([TASK, [DAY, "departure", "missing"]], offline, True)
    if status == 429:
        assert pc.sync([[DAY, "departure", "missing"]], offline, True) == 1
    pc.fetch_day.assert_called_once()
    pc.transfer.assert_not_called()


def test_budget(offline, monkeypatch):
    monkeypatch.setattr(pc, "BUDGET", 2)
    path = offline / "history"
    assert pc.reserve(path, "a")
    assert not pc.reserve(path, "a")
    assert pc.reserve(path, "b")
    assert not pc.reserve(path, "c")


def test_local_budget_is_not_an_error(offline, monkeypatch, caplog):
    monkeypatch.setattr(pc, "reserve", lambda *args: False)
    caplog.set_level("INFO")
    assert pc.sync([TASK], offline, True) == 0
    assert "différés=1 erreurs=0" in caplog.text
    pc.fetch_day.assert_not_called()
    pc.transfer.assert_not_called()


def test_partial_summary(offline, caplog):
    pc.transfer.return_value = True
    caplog.set_level("INFO")
    assert pc.sync([TASK], offline, True) == 0
    assert "confirmés=0 partiels=1 différés=0 erreurs=0" in caplog.text


def test_partial_replay(offline, monkeypatch, capsys):
    import mongomock
    from infra.airflow.opensky_audit import check_pair
    from pipelines.batch.bronze import ingestion_tracker
    from pipelines.batch.silver.opensky import read_observations

    db = mongomock.MongoClient().dst
    monkeypatch.setattr(ingestion_tracker, "get_mongo_db", lambda: db)
    db.bronze_schedules.insert_one(dict(server.AF, target_date_str=DAY))
    data = document()
    data["raw_data"].append(dict(data["raw_data"][0], firstSeen=None))
    payload = json.dumps(data).encode()
    digest = hashlib.sha256(payload).hexdigest()
    for _ in range(2):
        (offline / ("." + NAME + ".part")).write_bytes(payload)
        server.receive(db, NAME, digest)
        assert (offline / "processed" / NAME).read_bytes() == payload
        assert "PARTIAL=1" in capsys.readouterr().out
    assert db.bronze_opensky.count_documents({}) == 1
    assert db.opensky_imports.find_one({"_id": digest})["quarantine"] == [
        {"index": 1, "missing": ["firstSeen"]}
    ]
    log = db.ingestion_logs.find_one()
    assert log["status"] == "PARTIAL" and log["attempts"] == 1
    assert (log["extracted_records"], log["stored_records"], log["rejected_records"]) == (2, 1, 1)
    pair = DAY, "arrival"
    assert not server.plan(db, NOW, pair)
    assert read_observations(db, [pair]) == ([], {pair: "incomplete"})
    assert check_pair(db, offline, *pair) == "import_partiel"
    db.bronze_opensky.delete_many({})
    assert server.plan(db, NOW, pair) == [[*pair, "repair"]]
    (offline / ("." + NAME + ".part")).write_bytes(payload)
    server.receive(db, NAME, digest)
    assert not server.plan(db, NOW, pair)


def test_no_usable_observations():
    data = document()
    data["raw_data"][0]["firstSeen"] = None
    payload = json.dumps(data).encode()
    with pytest.raises(ValueError, match="Aucune observation"):
        server.accept(None, NAME, hashlib.sha256(payload).hexdigest(), payload, NOW)


def test_checksum_outside_and_duplicate(offline):
    data = document()
    with pytest.raises(ValueError):
        server.accept(None, NAME, "bad", b"{}", NOW)
    data["raw_data"] *= 2
    for _ in range(2):
        payload = json.dumps(data).encode()
        with pytest.raises(ValueError, match="Doublon"):
            server.accept(None, NAME, hashlib.sha256(payload).hexdigest(), payload, NOW)
        data["raw_data"] = [{**data["raw_data"][0], "lastSeen": int(NOW.timestamp())}]


def test_import_archive_resume(offline, monkeypatch):
    db = Mock()
    db.bronze_schedules.distinct.return_value = [DAY]
    db.bronze_schedules.find_one.return_value = {"_id": 1}
    db.bronze_opensky.find.return_value = []
    db.opensky_imports.find.return_value = []
    db.ingestion_logs.find_one.return_value = None
    db.ingestion_logs.find.return_value = []
    tracker = Mock()
    monkeypatch.setattr(importer, "IngestionTracker", lambda: tracker)

    def store(rows, **kwargs):
        db.bronze_opensky.find.return_value = rows
        db.bronze_opensky.count_documents.return_value = len(rows)

    def manifest(query, update, **kwargs):
        db.opensky_imports.find.return_value = [{**query, **update["$setOnInsert"]}]

    def success(run, **kwargs):
        log = dict(server.SKY, direction="arrival", target_date_str=DAY, status="SUCCESS")
        log["stored_records"] = kwargs["stored"]
        db.ingestion_logs.find.return_value = [log]
        db.ingestion_logs.find_one.return_value = log

    tracker.success.side_effect = success
    db.bronze_opensky.insert_many.side_effect = store
    db.opensky_imports.update_one.side_effect = manifest
    payload = json.dumps(document()).encode()
    digest = hashlib.sha256(payload).hexdigest()
    part = offline / ("." + NAME + ".part")
    part.write_bytes(payload)
    archive = server.archive
    monkeypatch.setattr(server, "archive", Mock(side_effect=OSError))
    with pytest.raises(OSError):
        server.receive(db, NAME, digest)
    assert server.plan(db, NOW)[0] == [DAY, "arrival", "repair"]
    monkeypatch.setattr(server, "archive", archive)
    part.write_bytes(payload)
    server.receive(db, NAME, digest)
    assert (offline / "processed" / NAME).read_bytes() == payload
    assert not part.exists()
    assert server.plan(db, NOW) == [[DAY, "departure", "missing"]]
    db.bronze_opensky.insert_many.assert_called_once()
    tracker.start.assert_called_once()


def test_transfer_protocol(tmp_path, monkeypatch):
    path = tmp_path / NAME
    path.write_bytes(b"demo")
    digest = hashlib.sha256(b"demo").hexdigest()
    scp = Mock()
    ssh = Mock(return_value=f"OK {NAME} 1")
    monkeypatch.setattr(pc.subprocess, "run", scp)
    monkeypatch.setattr(pc.subprocess, "check_output", ssh)
    assert pc.transfer(path) is False
    assert scp.call_args.args[0][-1].endswith(f"/.{NAME}.part")
    command = ssh.call_args.args[0]
    assert "BatchMode=yes" in command
    assert "StrictHostKeyChecking=yes" in command
    assert "DST_PRODUCTION_ENABLED=1" in command[-1]
    assert command[-1].endswith(f"--receive {NAME} {digest}")
    pc.ssh()
    assert "DST_PRODUCTION_ENABLED=0" in ssh.call_args.args[0][-1]
    ssh.return_value = f"OK {NAME} 715 PARTIAL=1"
    assert pc.transfer(path) is True
    ssh.return_value = f"OK {NAME} 715 PARTIAL=0"
    with pytest.raises(RuntimeError, match="Réception non confirmée"):
        pc.transfer(path)


@pytest.mark.parametrize("index", [-1, 2, True, "1"])
def test_invalid_quarantine_index(index):
    manifest = dict(
        observation_ids=["a"],
        records=2,
        unique_records=1,
        quarantine=[{"index": index, "missing": ["firstSeen"]}],
    )
    log = dict(status="PARTIAL", stored_records=1, rejected_records=1)
    assert server.state(log, [manifest], {"a"}, NOW) == "conflict"


def test_multiple_exports(offline):
    (offline / NAME).touch()
    (offline / NAME.replace("a" * 32, "b" * 32)).touch()
    assert pc.sync([TASK], offline, True) == 1
    pc.fetch_day.assert_not_called()
    pc.transfer.assert_not_called()


def test_limit_counts_404(offline):
    pc.fetch_day.side_effect = pc.FlightError("404", 404)
    assert pc.sync([TASK, [DAY, "departure", "missing"]], offline, True, 1) == 1
    pc.fetch_day.assert_called_once()


def test_retry_header(monkeypatch):
    from pipelines.batch.bronze import opensky

    response = Mock(status_code=429, headers={"X-Rate-Limit-Retry-After-Seconds": "780"})
    monkeypatch.setattr(opensky.requests, "get", Mock(return_value=response))
    with pytest.raises(pc.FlightError) as error:
        opensky.fetch_day(NOW.date() - timedelta(days=1), "arrival", Mock())
    assert error.value.retry_after == 780


@pytest.mark.parametrize("ids", [["a", "a"], "a", [None], [{}], None])
def test_invalid_manifest_is_not_complete(ids):
    log = {"status": "SUCCESS", "stored_records": 1}
    manifest = {"observation_ids": ids, "unique_records": 1}
    assert server.state(log, [manifest], {"a"}, NOW) == "conflict"


def test_duplicate_ids_rejected_by_all_readers(offline):
    import mongomock
    from infra.airflow.opensky_audit import check_pair
    from pipelines.batch.silver.opensky import read_observations

    db = mongomock.MongoClient().dst
    pair = DAY, "arrival"
    scope = dict(server.SKY, target_date_str=DAY, direction="arrival")
    db.bronze_schedules.insert_one(dict(server.AF, target_date_str=DAY))
    db.ingestion_logs.insert_one(dict(scope, status="SUCCESS", stored_records=1))
    db.opensky_imports.insert_one(dict(scope, observation_ids=["a", "a"], unique_records=1))
    db.bronze_opensky.insert_one(dict(scope, _id="a", raw_data={}))

    assert server.plan(db, NOW, pair) == [[DAY, "arrival", "conflict"]]
    assert read_observations(db, [pair]) == ([], {pair: "incomplete"})
    assert check_pair(db, offline, *pair) == "volume_incoherent"
