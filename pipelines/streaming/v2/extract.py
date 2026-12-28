"""Extraction bornée de Gold pour le rejeu historique, sans publication."""

import os
from contextlib import closing
from datetime import date

import psycopg2
from psycopg2.extras import RealDictCursor

from .contracts import ReplayEvent, ReplayInput

DATABASE = "dst_gold_test"
HOST = "127.0.0.1"
QUERY = """
SELECT m.movement_id, m.target_date, f.feature_version,
       f.direction, f.departure_airport, f.arrival_airport,
       f.scheduled_utc, f.decision_utc, f.prior_route_flights,
       f.prior_route_avg_delay_minutes,
       f.prior_route_delay_rate::double precision AS prior_route_delay_rate,
       (f.movement_id IS NOT NULL AND f.scheduled_utc = m.scheduled_utc
        AND f.direction = m.direction
        AND f.departure_airport IS NOT DISTINCT FROM m.departure_airport
        AND f.arrival_airport IS NOT DISTINCT FROM m.arrival_airport) AS aligned
FROM dst_gold.gold_movements AS m
LEFT JOIN dst_gold.gold_ml_features_v2 AS f ON f.movement_id = m.movement_id
WHERE m.is_eligible AND m.airport = 'CDG' AND m.source = 'airfrance_klm'
  AND m.target_date BETWEEN %s AND %s
ORDER BY f.decision_utc, m.movement_id
LIMIT %s
"""


def _read(start, end, limit):
    raw = os.getenv("DST_GOLD_TEST_PORT", "")
    if not raw.isascii() or not raw.isdecimal() or len(raw) > 5 or not 1 <= int(raw) <= 65535:
        raise ValueError("Port local DST_GOLD_TEST_PORT obligatoire")
    with closing(
        psycopg2.connect(
            host=HOST,
            hostaddr=HOST,
            port=int(raw),
            dbname=DATABASE,
            connect_timeout=5,
            application_name="dst_streaming_replay_v2",
            options="-c default_transaction_read_only=on -c statement_timeout=30000",
        )
    ) as conn:
        conn.set_session(readonly=True, autocommit=False, isolation_level="REPEATABLE READ")
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    "SELECT current_database() AS db, current_setting('transaction_read_only') AS ro"
                )
                if cur.fetchone() != {"db": DATABASE, "ro": "on"}:
                    raise ValueError("Connexion Gold de test en lecture seule requise")
                cur.execute(QUERY, (start, end, limit + 1))
                return cur.fetchall()
        finally:
            conn.rollback()


def extract_events(
    start: date, end: date, *, horizon_minutes: int, limit: int = 5000
) -> list[ReplayEvent]:
    """Valider le lot entier avant de le remettre au producteur. Dates AF-KLM incluses."""
    if any(type(day) is not date or day.year != 2026 for day in (start, end)) or start > end:
        raise ValueError("Période AF-KLM 2026 invalide")
    if type(horizon_minutes) is not int or horizon_minutes < 0:
        raise ValueError("Horizon entier positif ou nul requis")
    if type(limit) is not int or not 1 <= limit <= 50000:
        raise ValueError("Limite attendue entre 1 et 50 000")
    rows = _read(start, end, limit)
    if len(rows) > limit:
        raise ValueError("Lot trop volumineux, réduire la période ou adapter la limite")
    events: list[ReplayEvent] = []
    seen = set()
    for row in rows:
        if row.get("aligned") is not True:
            raise ValueError("Variables Gold absentes ou désalignées")
        try:
            event = ReplayEvent(
                schema_version="2.0",
                event_type="cdg.historical.prediction",
                movement_id=row["movement_id"],
                target_date=row["target_date"],
                feature_version=row["feature_version"],
                payload=ReplayInput.model_validate({k: row[k] for k in ReplayInput.model_fields}),
            )
        except (KeyError, ValueError, TypeError, OverflowError):
            raise ValueError("Données Gold incompatibles avec le contrat V2") from None
        if not start <= event.target_date <= end or event.movement_id in seen:
            raise ValueError("Mouvement hors période ou dupliqué")
        if event.horizon_minutes != horizon_minutes:
            raise ValueError("Horizon Gold incompatible")
        if events and events[0].feature_version != event.feature_version:
            raise ValueError("Versions Gold multiples")
        seen.add(event.movement_id)
        events.append(event)
    return events
