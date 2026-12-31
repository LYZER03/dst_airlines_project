"""Accès FastAPI V2 à la copie locale Gold, sans connexion à l'import."""

import os
from collections.abc import Iterator
from contextlib import closing

import psycopg2
from fastapi import HTTPException, status
from psycopg2.extensions import connection

GOLD_DATABASE = "dst_gold_test"
GOLD_SCHEMA = "dst_gold"
LOOPBACK = "127.0.0.1"


def _unavailable():
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Base Gold de test indisponible",
    )


def _test_port() -> int:
    raw = os.environ.get("DST_GOLD_TEST_PORT", "")
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 5 or not 1 <= int(raw) <= 65535:
        raise _unavailable()
    return int(raw)


def get_gold_connection() -> Iterator[connection]:
    """Dépendance pour les futures routes synchrones V2.

    Paramètres d'authentification fournis par libpq. Aucun repli sur la base
    historique. Les routes utilisent des requêtes paramétrées, des noms de
    tables qualifiés et ne terminent jamais elles-mêmes la transaction.
    """
    mode = os.getenv("DST_GOLD_TRANSPORT", "loopback")
    if mode == "docker-test":
        if any(os.getenv(k) for k in ("PGHOSTADDR", "PGSERVICE", "PGPASSWORD")):
            raise _unavailable()
        endpoint = dict(
            host="gold-test",
            port=5432,
            user="dst_api_reader",
            passfile="/run/secrets/gold_reader",
        )
    elif mode == "loopback":
        endpoint = dict(host=LOOPBACK, hostaddr=LOOPBACK, port=_test_port())
    else:
        raise _unavailable()
    try:
        with closing(
            psycopg2.connect(
                **endpoint,
                dbname=GOLD_DATABASE,
                connect_timeout=5,
                application_name="dst_airlines_api_v2",
                options="-c default_transaction_read_only=on -c statement_timeout=10000",
            )
        ) as conn:
            conn.set_session(readonly=True, autocommit=False, isolation_level="REPEATABLE READ")
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT current_database(), current_setting('transaction_read_only'), "
                    "to_regclass('dst_gold.gold_movements') IS NOT NULL"
                )
                if cursor.fetchone() != (GOLD_DATABASE, "on", True):
                    raise _unavailable()
                if mode == "docker-test":
                    cursor.execute("SELECT session_user, current_user")
                    if cursor.fetchone() != ("dst_api_reader", "dst_api_reader"):
                        raise _unavailable()
            try:
                yield conn
            finally:
                # Ne valider aucune transaction, même si la requête HTTP réussit.
                conn.rollback()
    except psycopg2.Error:
        raise _unavailable() from None
