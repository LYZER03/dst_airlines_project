"""Accès en lecture seule à la copie locale Gold, sans connexion à l'import."""

import os
from collections.abc import Iterator
from contextlib import closing, contextmanager

import psycopg2
from psycopg2.extensions import connection

GOLD_DATABASE = "dst_gold_test"
GOLD_SCHEMA = "dst_gold"
LOOPBACK = "127.0.0.1"


class GoldUnavailable(Exception):
    """La connexion de test est absente ou ses garanties ne sont pas vérifiées."""


def _diagnostic(error):
    """Ne jamais renvoyer le message brut de libpq, qui peut contenir des identifiants."""
    if isinstance(error, psycopg2.errors.InsufficientPrivilege):
        return "Droits insuffisants. Vérifiez USAGE sur dst_gold et SELECT sur les deux tables."
    if isinstance(error, psycopg2.errors.UndefinedTable):
        return "Table Gold absente. Vérifiez le schéma dst_gold et le lot chargé."
    if isinstance(error, psycopg2.errors.QueryCanceled):
        return "Requête interrompue. Vérifiez le délai de réponse de PostgreSQL."
    # Lors de la connexion, libpq ne fournit pas toujours un code SQLSTATE.
    message = str(error).lower()
    if "no password supplied" in message or "aucun mot de passe" in message:
        return (
            "PostgreSQL demande un mot de passe. Vérifiez PGUSER et le fichier pgpass "
            "(127.0.0.1, port local du tunnel, dst_gold_test, compte de lecture)."
        )
    if "authentication failed" in message or "authentification" in message:
        return "Authentification refusée. Vérifiez le compte PGUSER et son entrée pgpass."
    if "does not exist" in message or "n’existe pas" in message or "n'existe pas" in message:
        return "Base ou rôle introuvable. Vérifiez la destination du tunnel et PGUSER."
    if isinstance(error, psycopg2.OperationalError):
        return "Connexion interrompue ou refusée. Vérifiez le tunnel SSH et le port PostgreSQL."
    return "Erreur SQL pendant la lecture de Gold."


def _test_port() -> int:
    raw = os.environ.get("DST_GOLD_TEST_PORT", "")
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 5 or not 1 <= int(raw) <= 65535:
        raise GoldUnavailable("DST_GOLD_TEST_PORT doit être un nombre entre 1 et 65535.")
    return int(raw)


@contextmanager
def gold_session(application_name: str) -> Iterator[connection]:
    """Ouvrir une transaction de lecture sans repli sur la base historique."""
    mode = os.getenv("DST_GOLD_TRANSPORT", "loopback")
    if mode == "docker-test":
        if any(os.getenv(k) for k in ("PGHOSTADDR", "PGSERVICE", "PGPASSWORD")):
            raise GoldUnavailable()
        endpoint = dict(
            host="gold-test",
            port=5432,
            user="dst_api_reader",
            passfile="/run/secrets/gold_reader",
        )
    elif mode == "loopback":
        endpoint = dict(host=LOOPBACK, hostaddr=LOOPBACK, port=_test_port())
    else:
        raise GoldUnavailable()
    try:
        with closing(
            psycopg2.connect(
                **endpoint,
                dbname=GOLD_DATABASE,
                connect_timeout=5,
                application_name=application_name,
                options="-c default_transaction_read_only=on -c statement_timeout=10000",
            )
        ) as conn:
            conn.set_session(readonly=True, autocommit=False, isolation_level="REPEATABLE READ")
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT current_database(), current_setting('transaction_read_only'), "
                    "to_regclass('dst_gold.gold_movements') IS NOT NULL"
                )
                state = cursor.fetchone()
                if state == (GOLD_DATABASE, "on", False):
                    raise GoldUnavailable("Table dst_gold.gold_movements absente.")
                if state != (GOLD_DATABASE, "on", True):
                    raise GoldUnavailable("Base inattendue ou lecture seule non garantie.")
                if mode == "docker-test":
                    cursor.execute("SELECT session_user, current_user")
                    if cursor.fetchone() != ("dst_api_reader", "dst_api_reader"):
                        raise GoldUnavailable()
            try:
                yield conn
            finally:
                # Ne valider aucune transaction, même en cas de succès.
                conn.rollback()
    except psycopg2.Error as error:
        raise GoldUnavailable(_diagnostic(error)) from None
