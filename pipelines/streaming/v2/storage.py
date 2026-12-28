"""Une transaction PostgreSQL par prédiction, sans création automatique de table."""

import os
import re
from contextlib import closing, contextmanager

import psycopg2

from shared.api_v2 import PredictionOutput

from .contracts import ReplayEvent, encode

DATABASE = "dst_gold_test"
COLUMNS = (
    "event_key, archive_id, movement_id, target_date, direction, departure_airport, "
    "arrival_airport, scheduled_utc, decision_utc, feature_version, horizon_minutes, "
    "classifier, regressor, is_delayed_prediction, delay_probability, predicted_delay_minutes"
)
INSERT = f"""
    INSERT INTO dst_streaming.predictions_v2 ({COLUMNS})
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (event_key, archive_id) DO NOTHING
    RETURNING event_key
"""
LOOKUP = f"""
    SELECT {COLUMNS} FROM dst_streaming.predictions_v2
    WHERE event_key = %s AND archive_id = %s
"""


class PredictionConflict(RuntimeError):
    """La même clé et la même archive donnent deux résultats différents."""


class PredictionStore:
    def __init__(self, connection, archive_id: str):
        self._connection = connection
        self._archive = archive_id

    def save(self, event: ReplayEvent, prediction: PredictionOutput) -> bool:
        """True après insertion validée, False après confirmation d'un doublon identique."""
        key, _ = encode(event)
        result = PredictionOutput.model_validate(prediction.model_dump(), strict=True)
        event.prediction_body(result.model)
        payload = event.payload
        values = (
            key.decode("ascii"),
            self._archive,
            event.movement_id,
            event.target_date,
            payload.direction,
            payload.departure_airport,
            payload.arrival_airport,
            payload.scheduled_utc,
            payload.decision_utc,
            result.model.feature_version,
            result.model.horizon_minutes,
            result.model.classifier,
            result.model.regressor,
            result.is_delayed_prediction,
            result.delay_probability,
            result.predicted_delay_minutes,
        )
        conn = self._connection
        if conn.closed or conn.autocommit or conn.info.dbname != DATABASE:
            raise ValueError("Connexion transactionnelle de test requise")
        with conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT current_database()")
                if cursor.fetchone() != (DATABASE,):
                    raise ValueError("Base de test incorrecte")
                cursor.execute(INSERT, values)
                inserted = cursor.fetchone() is not None
                if not inserted:
                    cursor.execute(LOOKUP, values[:2])
                    if cursor.fetchone() != values:
                        raise PredictionConflict("Prédiction absente ou divergente après conflit")
        return inserted


@contextmanager
def open_store():
    if os.getenv("DST_ENV") != "test" or os.getenv("DST_PRODUCTION_ENABLED", "0") != "0":
        raise ValueError("Environnement de test explicite requis")
    if os.getenv("DST_STREAMING_WRITE_ENABLED") != "1":
        raise ValueError("Écriture de test non activée")
    archive = os.getenv("DST_STREAMING_ARCHIVE_ID", "")
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z_[0-9a-f]{32}", archive):
        raise ValueError("Nom de dossier de l’archive P3 requis")
    port = os.getenv("DST_GOLD_TEST_PORT", "")
    if not port.isascii() or not port.isdecimal() or len(port) > 5 or not 1 <= int(port) <= 65535:
        raise ValueError("Port local de test invalide")
    with closing(
        psycopg2.connect(
            host="127.0.0.1",
            hostaddr="127.0.0.1",
            port=int(port),
            dbname=DATABASE,
            connect_timeout=5,
            application_name="dst_streaming_storage_v2",
            options="-c statement_timeout=15000 -c lock_timeout=5000 -c timezone=UTC",
        )
    ) as conn:
        conn.set_session(autocommit=False, isolation_level="READ COMMITTED")
        yield PredictionStore(conn, archive)
