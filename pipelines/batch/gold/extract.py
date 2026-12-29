"""Lecture journalière de Silver 2026. Aucune connexion ouverte à l'import."""

import json
from collections import Counter
from datetime import UTC, date, datetime
from math import isclose, isfinite

from ..silver.transform_silver import AF, COLLECTION, DIRECTIONS

SILVER_VERSION = "2026.2"
COPY_FIELDS = (
    "source", "airport", "direction", "airline", "departure_airport", "arrival_airport",
    "aircraft_type", "delay_minutes", "is_eligible", "exclusion_reason",
    "weather_status", "weather_missing", "transform_version",
)
TIME_FIELDS = ("scheduled_utc", "actual_utc", "runway_utc")
FIELDS = COPY_FIELDS + TIME_FIELDS + (
    "flight_id", "flight_number", "bronze_id", "target_date_str", "processed_at",
    "weather", "opensky", "is_delayed",
)


def _utc(value):
    """PyMongo renvoie par défaut des dates BSON UTC sans tzinfo."""
    if value is None:
        return None
    if not isinstance(value, datetime):
        raise ValueError("Horodatage BSON attendu")
    if value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _identifier(value):
    if value is None or not str(value).strip():
        raise ValueError("Identifiant Silver absent")
    return str(value)


def _payload(value):
    if not isinstance(value, dict):
        raise ValueError("Objet JSON attendu")
    result = value.copy()
    if result.get("bronze_id") is not None:
        result["bronze_id"] = _identifier(result["bronze_id"])
    json.dumps(result, allow_nan=False)
    return result


def _check_target(doc, row):
    delay = row["delay_minutes"]
    if row["is_eligible"] is False:
        if delay is not None or doc["is_delayed"] is not None or not row["exclusion_reason"]:
            raise ValueError("Exclusion Silver incohérente")
        return
    planned, actual = row["scheduled_utc"], row["actual_utc"]
    if (
        row["is_eligible"] is not True
        or row["exclusion_reason"] is not None
        or planned is None
        or actual is None
        or type(delay) not in (int, float)
        or not isfinite(delay)
        or not isclose(delay, (actual - planned).total_seconds() / 60, rel_tol=0, abs_tol=1e-6)
        or doc["is_delayed"] != int(delay > 15)
    ):
        raise ValueError("Cible Silver incohérente")


def _movement(doc, day):
    if not set(FIELDS).issubset(doc) or doc["transform_version"] != SILVER_VERSION:
        raise ValueError("Document Silver incomplet ou version incompatible")
    row = {field: doc[field] for field in COPY_FIELDS}
    row.update({field: _utc(doc[field]) for field in TIME_FIELDS})
    row["target_date"] = day
    row["silver_processed_at"] = _utc(doc["processed_at"])
    if row["silver_processed_at"] is None:
        raise ValueError("Date de traitement Silver absente")
    for field in ("bronze_id", "flight_id"):
        row[field] = _identifier(doc[field])
    number = doc["flight_number"]
    row["flight_number"] = None if number is None else str(number)
    row["weather"] = _payload(doc["weather"])
    row["opensky"] = _payload(doc["opensky"])
    if not {"import_status", "match_status", "candidate_count"}.issubset(row["opensky"]):
        raise ValueError("Statut OpenSky incomplet")
    _check_target(doc, row)
    # PostgreSQL génère is_delayed et movement_id. Le chargeur ne doit pas les insérer.
    return row


def extract_day(db, day, *, expected_counts):
    """Extraire les mouvements, exclusions comprises, sur la copie de test uniquement.

    day : date ISO 2026. expected_counts : volumes indépendants validés en P1
    par direction, par exemple {"arrival": 350, "departure": 360}.
    Ne jamais déduire ces volumes du curseur à contrôler.
    """
    parsed = date.fromisoformat(day)
    if parsed.year != 2026 or parsed.isoformat() != day:
        raise ValueError("Date attendue au format AAAA-MM-JJ en 2026")
    if db.name != "dst_silver_test" or db.client.address != ("127.0.0.1", 27018):
        raise ValueError("Copie Silver isolée requise")
    if set(expected_counts) != set(DIRECTIONS) or any(
        type(n) is not int or n <= 0 for n in expected_counts.values()
    ):
        raise ValueError("Volumes de référence invalides")
    query = {**AF, "target_date_str": day}
    projection = {field: 1 for field in FIELDS}
    projection["_id"] = 0
    cursor = db[COLLECTION].find(query, projection)
    try:
        rows = [_movement(doc, parsed) for doc in cursor]
    finally:
        cursor.close()
    if Counter(row["direction"] for row in rows) != expected_counts:
        raise ValueError("Volumes Silver différents du bilan P1")
    if len({row["silver_processed_at"] for row in rows}) != 1:
        raise ValueError("Plusieurs lots Silver pour une même journée")
    # Source, aéroport et journée sont déjà fixés par la requête.
    keys = {(row["direction"], row["flight_id"]) for row in rows}
    if len(keys) != len(rows) or len({row["bronze_id"] for row in rows}) != len(rows):
        raise ValueError("Doublon Silver ou Bronze")
    return sorted(rows, key=lambda row: (row["direction"], row["flight_id"]))
