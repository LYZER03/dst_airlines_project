"""Vérifier les anciens points d'entrée sans toucher aux bases."""

import runpy
from importlib import import_module
from unittest.mock import Mock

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
