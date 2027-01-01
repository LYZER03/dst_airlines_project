"""Vérifier les anciens points d'entrée sans toucher aux bases."""

import runpy
import sys
from importlib import import_module
from unittest.mock import Mock

import mongomock
import pytest


@pytest.mark.parametrize(
    "module, destination",
    [("transform_silver", "silver_flights"), ("build_gold", "gold_ml_features")],
)
def test_legacy_entry_point(module, destination, monkeypatch, capsys):
    legacy = import_module(f"pipelines.batch.legacy_2025.{module}")
    wrapper = import_module(f"pipelines.batch.{module}")
    assert wrapper.main is legacy.main

    # Exécuter uniquement le raccourci, jamais le chargement historique.
    main = Mock()
    monkeypatch.setattr(legacy, "main", main)
    runpy.run_path(wrapper.__file__, run_name="__main__")
    main.assert_called_once_with()
    warning = capsys.readouterr().err
    assert "2025" in warning and destination in warning


@pytest.mark.parametrize(
    "module, destination",
    [("transform_silver", "silver_flights"), ("build_gold", "gold_ml_features")],
)
def test_confirmation_before_connecting(module, destination, monkeypatch):
    legacy = import_module(f"pipelines.batch.legacy_2025.{module}")
    wrapper = import_module(f"pipelines.batch.{module}")
    connect = Mock(side_effect=RuntimeError("connexion simulée"))
    monkeypatch.setattr(legacy, "MongoClient", connect)
    other = "silver_flights" if module == "build_gold" else "gold_ml_features"
    for args in ([], ["--confirm-replace", other], ["--confirm", destination]):
        monkeypatch.setattr(sys, "argv", [module, *args])
        with pytest.raises(SystemExit) as error:
            runpy.run_path(wrapper.__file__, run_name="__main__")
        assert error.value.code == 2
        connect.assert_not_called()

    with pytest.raises(RuntimeError, match="connexion simulée"):
        legacy.main(["--confirm-replace", destination])
    connect.assert_called_once()


def test_empty_silver_preserves_previous_data(monkeypatch):
    from pipelines.batch.legacy_2025 import transform_silver as legacy

    db = mongomock.MongoClient().history
    monkeypatch.setattr(legacy, "MongoClient", lambda uri: db.client)
    monkeypatch.setattr(legacy, "MONGO_DB", db.name)
    db.silver_flights.insert_one({"_id": "previous"})
    db.bronze_flights.insert_one(
        {
            "target_date_str": "2025-01-01",
            "raw_data": {"callsign": "BAW1", "firstSeen": 1735689000, "lastSeen": 1735689600},
        }
    )
    hourly = dict(
        time=["2025-01-01T00:00"],
        temperature_2m=[10],
        precipitation=[0],
        wind_speed_10m=[0],
        weather_code=[1],
    )
    db.bronze_weather.insert_one({"raw_data": {"hourly": hourly}})
    with pytest.raises(ValueError, match="Aucun vol Air France"):
        legacy.main(["--confirm-replace", "silver_flights"])
    assert list(db.silver_flights.find()) == [{"_id": "previous"}]


@pytest.mark.parametrize("failure", ["partial", "duplicate", "index", "options", None])
def test_silver_replacement(failure, monkeypatch):
    from pymongo.errors import BulkWriteError
    from pipelines.batch.legacy_2025.transform_silver import _publish_silver

    db = mongomock.MongoClient().history
    db.silver_flights.insert_one({"_id": "previous"})
    db.silver_flights.options = lambda: {"validator": {}} if failure == "options" else {}
    documents = [{"_id": "first"}, {"_id": "second"}]
    if failure == "partial":
        monkeypatch.setattr(mongomock.Collection, "count_documents", lambda *args: 1)
    if failure == "index":
        db.silver_flights.create_index("bronze_id")
    if failure == "duplicate":
        documents[1]["_id"] = "first"

    if failure:
        with pytest.raises(BulkWriteError if failure == "duplicate" else RuntimeError):
            _publish_silver(db, documents)
        assert list(db.silver_flights.find()) == [{"_id": "previous"}]
    else:
        _publish_silver(db, documents)
        assert list(db.silver_flights.find()) == documents
    assert db.list_collection_names() == ["silver_flights"]
