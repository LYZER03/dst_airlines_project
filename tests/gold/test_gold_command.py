"""Vérifier le bilan local sans connexion réseau."""

import sqlite3
from unittest.mock import MagicMock

import psycopg2
import pytest

from scripts.gold import main, report


@pytest.fixture
def cursor():
    db = sqlite3.connect(":memory:")
    db.executescript("""
        ATTACH ':memory:' AS dst_gold;
        CREATE TABLE dst_gold.gold_movements (
            movement_id INTEGER, target_date TEXT, is_eligible BOOLEAN,
            is_delayed INTEGER, exclusion_reason TEXT
        );
        CREATE TABLE dst_gold.gold_ml_features_v2 (movement_id INTEGER);
    """)
    try:
        yield db.cursor()
    finally:
        db.close()


def test_offline(monkeypatch, capsys):
    monkeypatch.setattr(psycopg2, "connect", lambda **kw: pytest.fail("Connexion"))
    assert main(["--demo"]) == 0
    result = capsys.readouterr().out
    assert "FICTIF" in result
    assert "Mouvements : 3 | Éligibles : 2 | Exclus : 1" in result
    assert "1 sur 2 (50,0 %)" in result
    assert "Vol annulé (cancelled) : 1 | exemple movement_id=3" in result


def test_empty(cursor, capsys):
    assert report(cursor) == 1
    assert "Aucun mouvement" in capsys.readouterr().out


def test_only_exclusions(cursor, capsys):
    cursor.executescript("""
        INSERT INTO dst_gold.gold_movements VALUES
            (12, '2026-01-01', FALSE, NULL, 'missing_times'),
            (11, '2026-01-01', FALSE, NULL, 'missing_times');
        PRAGMA query_only = ON;
    """)
    assert report(cursor) == 0
    result = capsys.readouterr().out
    assert "non calculable" in result
    assert "(missing_times) : 2 | exemple movement_id=11" in result


def test_same_total_wrong_movements(cursor, capsys):
    cursor.executescript("""
        INSERT INTO dst_gold.gold_movements VALUES
            (1, '2026-01-01', TRUE, 0, NULL),
            (2, '2026-01-01', FALSE, NULL, 'cancelled');
        INSERT INTO dst_gold.gold_ml_features_v2 VALUES (2);
    """)
    assert report(cursor) == 1
    assert "1 éligible(s) sans ligne ML, 1 exclu(s)" in capsys.readouterr().out


def test_default_uses_reader(monkeypatch, capsys):
    monkeypatch.setenv("DST_GOLD_TRANSPORT", "loopback")
    monkeypatch.setenv("DST_GOLD_TEST_PORT", "55432")
    connect = MagicMock()
    monkeypatch.setattr(psycopg2, "connect", connect)
    db = connect.return_value
    cursor = db.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [
        ("dst_gold_test", "on", True),
        ("2026-01-01", "2026-02-01", 3, 3, 3, 1, 0, 0),
    ]
    assert main([]) == 0
    assert "33,3 %" in capsys.readouterr().out
    assert connect.call_args.kwargs["dbname"] == "dst_gold_test"
    assert db.set_session.call_args.kwargs["readonly"]
    db.rollback.assert_called_once()
    db.commit.assert_not_called()


def test_missing_port(monkeypatch, capsys):
    monkeypatch.setenv("DST_GOLD_TRANSPORT", "loopback")
    monkeypatch.delenv("DST_GOLD_TEST_PORT", raising=False)
    monkeypatch.setattr(psycopg2, "connect", lambda **kw: pytest.fail("Connexion"))
    assert main([]) == 2
    assert "DST_GOLD_TEST_PORT" in capsys.readouterr().err


@pytest.mark.parametrize(
    "error, hint",
    [
        (psycopg2.OperationalError("no password supplied"), "pgpass"),
        (psycopg2.OperationalError("password authentication failed"), "PGUSER"),
        (psycopg2.OperationalError("Connection refused"), "tunnel SSH"),
        (psycopg2.errors.InsufficientPrivilege("denied"), "SELECT"),
        (psycopg2.errors.UndefinedTable("missing"), "Table Gold absente"),
    ],
)
def test_safe_diagnostic(monkeypatch, capsys, error, hint):
    monkeypatch.setenv("DST_GOLD_TRANSPORT", "loopback")
    monkeypatch.setenv("DST_GOLD_TEST_PORT", "15433")
    failure = type(error)(f"{error} private-detail")
    monkeypatch.setattr(psycopg2, "connect", MagicMock(side_effect=failure))
    assert main([]) == 2
    output = capsys.readouterr().err
    assert hint in output
    assert "private-detail" not in output
