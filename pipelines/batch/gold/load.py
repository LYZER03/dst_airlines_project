"""Chargement transactionnel de la copie Gold de test, sans ouverture de connexion.

Le lot doit couvrir tout le périmètre de la base de test. Une ancienne clé
absente du lot provoque un rollback, jamais une suppression automatique.
"""

from psycopg2.extensions import TRANSACTION_STATUS_IDLE
from psycopg2.extras import Json, execute_values

from .extract import COPY_FIELDS, TIME_FIELDS
from .quality import KEYS, validate_gold

TEST_DATABASE = "dst_gold_test"
MOVEMENTS = "gold_movements"
FEATURES = "gold_ml_features_v2"
CONFLICT = {
    MOVEMENTS: ("source", "airport", "direction", "target_date", "flight_id"),
    FEATURES: ("movement_id",),
    **KEYS,
}
# Liste fermée : aucune colonne générée et aucun identifiant SQL issu des données.
COLUMNS = {
    MOVEMENTS: COPY_FIELDS + TIME_FIELDS + (
        "flight_id", "flight_number", "bronze_id", "target_date", "silver_processed_at",
        "weather", "opensky",
    ),
    FEATURES: (
        "movement_id", "decision_utc", "scheduled_utc", "direction",
        "departure_airport", "arrival_airport", "prior_route_flights",
        "prior_route_avg_delay_minutes", "prior_route_delay_rate", "is_delayed",
        "feature_version",
    ),
    "gold_daily_kpis": KEYS["gold_daily_kpis"] + (
        "total_movements", "eligible_movements", "cancelled_movements",
        "delayed_movements", "avg_delay_minutes",
    ),
    "gold_route_stats": KEYS["gold_route_stats"] + (
        "eligible_movements", "delayed_movements", "avg_delay_minutes", "median_delay_minutes",
    ),
    "gold_hourly_traffic": KEYS["gold_hourly_traffic"] + ("scheduled_movements",),
}


def _statement(table):
    columns = COLUMNS[table]
    keys = CONFLICT[table]
    updates = [f"{name} = EXCLUDED.{name}" for name in columns if name not in keys]
    updates.append("loaded_at = CURRENT_TIMESTAMP")
    return (
        f"INSERT INTO dst_gold.{table} ({', '.join(columns)}) VALUES %s "
        f"ON CONFLICT ({', '.join(keys)}) DO UPDATE SET {', '.join(updates)}"
    )


def _upsert(cursor, table, rows):
    if not rows:
        return
    columns = COLUMNS[table]
    values = (
        tuple(Json(row[k]) if k in ("weather", "opensky") else row[k] for k in columns)
        for row in rows
    )
    execute_values(cursor, _statement(table), values, page_size=500)


def _write_snapshot(cursor, movements, features, aggregations):
    cursor.execute("SELECT current_database()")
    if cursor.fetchone()[0] != TEST_DATABASE:
        raise ValueError("Base PostgreSQL de test requise")
    cursor.execute("SET LOCAL TIME ZONE 'UTC'")
    cursor.execute("SET LOCAL lock_timeout = '5s'")
    tables = ", ".join(f"dst_gold.{name}" for name in COLUMNS)
    cursor.execute(f"LOCK TABLE {tables} IN SHARE ROW EXCLUSIVE MODE")
    _upsert(cursor, MOVEMENTS, movements)

    # La clé technique PostgreSQL est conservée lors d'un rejeu.
    cursor.execute("SELECT bronze_id, movement_id FROM dst_gold.gold_movements")
    ids = dict(cursor.fetchall())
    if set(ids) != {row["bronze_id"] for row in movements}:
        raise ValueError("Périmètre des mouvements différent du lot complet")
    ml_rows = [{**data, "movement_id": ids[uid]} for uid, data in features.items()]
    _upsert(cursor, FEATURES, ml_rows)
    for table in KEYS:
        _upsert(cursor, table, aggregations[table])

    # Après les upserts, toute clé résiduelle augmente le volume attendu.
    counts = {MOVEMENTS: len(movements), FEATURES: len(features)}
    counts.update({table: len(aggregations[table]) for table in KEYS})
    for table, expected in counts.items():
        cursor.execute(f"SELECT count(*) FROM dst_gold.{table}")
        if cursor.fetchone()[0] != expected:
            raise ValueError(f"Volume PostgreSQL incohérent pour {table}")
    cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
    return counts


def load_gold(movements, features, aggregations, *, expected_by_day, horizon_minutes,
              history_cutoff_utc=None, execute=False, connection=None, simulated_lag_minutes=None):
    """Simulation par défaut. En écriture, fournir une connexion psycopg2 dédiée.

    Créer le schéma séparément. La connexion doit être inactive, sans autocommit.
    L'appelant reste responsable de sa fermeture.
    """
    report = validate_gold(
        movements, features, aggregations,
        expected_by_day=expected_by_day,
        horizon_minutes=horizon_minutes,
        history_cutoff_utc=history_cutoff_utc,
        simulated_lag_minutes=simulated_lag_minutes,
    )
    if execute is False:
        return {"mode": "dry_run", "quality": report}
    if execute is not True or connection is None:
        raise ValueError("Écriture explicite et connexion dédiée requises")
    if connection.closed or connection.autocommit:
        raise ValueError("Connexion ouverte sans autocommit requise")
    if connection.get_transaction_status() != TRANSACTION_STATUS_IDLE:
        raise ValueError("Transaction déjà active")
    if connection.info.dbname != TEST_DATABASE:
        raise ValueError("Base PostgreSQL de test requise")
    # Le contexte psycopg2 valide à la sortie ou annule la transaction sur erreur.
    with connection:
        with connection.cursor() as cursor:
            counts = _write_snapshot(cursor, movements, features, aggregations)
    return {"mode": "test", "quality": report, "counts": counts}
