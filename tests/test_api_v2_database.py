"""Dépendance Gold V2 sur doublures, sans serveur PostgreSQL."""

from contextlib import contextmanager
from unittest.mock import MagicMock

import psycopg2
import pytest
from fastapi import HTTPException

from services.backend.v2 import database

session = contextmanager(database.get_gold_connection)


@pytest.fixture
def connect(monkeypatch):
    monkeypatch.delenv("DST_GOLD_TRANSPORT", raising=False)
    monkeypatch.setenv("DST_GOLD_TEST_PORT", "55432")
    stub = MagicMock()
    cursor = stub.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = ("dst_gold_test", "on", True)
    monkeypatch.setattr(database.psycopg2, "connect", stub)
    return stub


def test_read_only_and_close(connect):
    with session() as conn:
        assert conn is connect.return_value
        args = connect.call_args.kwargs
        assert args["host"] == args["hostaddr"] == "127.0.0.1"
        assert args["port"] == 55432
        assert args["dbname"] == "dst_gold_test"
        assert "default_transaction_read_only=on" in args["options"]
        conn.set_session.assert_called_once_with(
            readonly=True, autocommit=False, isolation_level="REPEATABLE READ"
        )
    conn.rollback.assert_called_once()
    conn.commit.assert_not_called()
    conn.close.assert_called_once()


@pytest.mark.parametrize("port", [None, "", "-1", "0", "65536", "abc", "5432.0"])
def test_no_fallback(connect, monkeypatch, port):
    if port is None:
        monkeypatch.delenv("DST_GOLD_TEST_PORT")
    else:
        monkeypatch.setenv("DST_GOLD_TEST_PORT", port)
    with pytest.raises(HTTPException) as exc, session():
        pytest.fail("Connexion inattendue")
    assert exc.value.status_code == 503
    connect.assert_not_called()


@pytest.mark.parametrize(
    "reply",
    [("dst_db", "on", True), ("dst_gold_test", "off", True), ("dst_gold_test", "on", False)],
)
def test_wrong_server_state(connect, reply):
    cursor = connect.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = reply
    with pytest.raises(HTTPException) as exc, session():
        pytest.fail("Base non conforme acceptée")
    assert exc.value.status_code == 503
    connect.return_value.close.assert_called_once()


def test_connection_error_is_generic(connect):
    connect.side_effect = psycopg2.OperationalError("internal detail")
    with pytest.raises(HTTPException) as exc, session():
        pytest.fail("Connexion inattendue")
    assert exc.value.status_code == 503
    assert "internal detail" not in exc.value.detail


def test_query_failure_is_not_empty_data(connect):
    with pytest.raises(HTTPException) as exc, session():
        raise psycopg2.ProgrammingError("internal detail")
    assert exc.value.status_code == 503
    assert "internal detail" not in exc.value.detail
    connect.return_value.rollback.assert_called_once()
    connect.return_value.close.assert_called_once()


def test_http_exception_preserved(connect):
    with pytest.raises(HTTPException) as exc, session():
        raise HTTPException(status_code=404, detail="Mouvement absent")
    assert exc.value.status_code == 404
    connect.return_value.close.assert_called_once()


@pytest.fixture
def docker_test(connect, monkeypatch):
    monkeypatch.setenv("DST_GOLD_TRANSPORT", "docker-test")
    for name in ("PGHOSTADDR", "PGSERVICE", "PGPASSWORD", "DST_GOLD_TEST_PORT"):
        monkeypatch.delenv(name, raising=False)
    return connect


def test_docker_reader(docker_test):
    cursor = docker_test.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [
        ("dst_gold_test", "on", True),
        ("dst_api_reader", "dst_api_reader"),
    ]
    with session():
        args = docker_test.call_args.kwargs
        assert args["host"] == "gold-test" and args["port"] == 5432
        assert args["user"] == "dst_api_reader" and args["dbname"] == "dst_gold_test"
        assert args["passfile"] == "/run/secrets/gold_reader"
        assert "hostaddr" not in args and "password" not in args
    docker_test.return_value.rollback.assert_called_once()


@pytest.mark.parametrize("name", ["PGHOSTADDR", "PGSERVICE", "PGPASSWORD", "DST_GOLD_TRANSPORT"])
def test_docker_rejects_override(docker_test, monkeypatch, name):
    monkeypatch.setenv(name, "unexpected")
    with pytest.raises(HTTPException) as exc, session():
        pytest.fail("Unexpected connection")
    assert exc.value.status_code == 503
    docker_test.assert_not_called()


def test_docker_rejects_admin(docker_test):
    cursor = docker_test.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchone.side_effect = [
        ("dst_gold_test", "on", True),
        ("dst_gold", "dst_gold"),
    ]
    with pytest.raises(HTTPException) as exc, session():
        pytest.fail("Unexpected role")
    assert exc.value.status_code == 503
    docker_test.return_value.close.assert_called_once()
