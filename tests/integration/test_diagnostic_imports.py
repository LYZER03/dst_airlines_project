"""Importer un diagnostic ne doit lancer ni requête ni publication."""

import runpy
from pathlib import Path
from unittest.mock import Mock

import pytest

DIAGNOSTICS = Path(__file__).resolve().parents[2] / "scripts" / "diagnostics"


@pytest.mark.parametrize("path", sorted(DIAGNOSTICS.rglob("*.py")), ids=lambda path: path.stem)
def test_import_without_service_calls(path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail(f"{path.name} a lancé une opération pendant son import")

    for target in (
        "kafka.KafkaProducer",
        "kafka.KafkaConsumer",
        "sqlalchemy.engine.Engine.__init__",
        "pandas.read_sql",
        "pymongo.MongoClient.__init__",
        "requests.sessions.Session.request",
    ):
        monkeypatch.setattr(target, forbidden)
    runpy.run_path(str(path), run_name="diagnostic_import")


def test_manual_producer_keeps_both_examples(monkeypatch):
    producer = Mock()
    monkeypatch.setattr("kafka.KafkaProducer", producer)
    monkeypatch.setattr("time.sleep", lambda _: None)
    runpy.run_path(str(DIAGNOSTICS / "legacy_2025" / "kafka_producer.py"), run_name="__main__")
    sent = producer.return_value.send.call_args_list
    assert [(call.args[0], call.kwargs["value"]["callsign"]) for call in sent] == [
        ("live_flights_topic", "AF1234"),
        ("live_flights_topic", "AF5678"),
    ]
