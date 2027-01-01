"""Écriture Bronze sans écrasement. Une variante distincte par contenu météo."""

import hashlib
import json
from datetime import datetime, timezone

from pipelines.batch.bronze.open_meteo import LATITUDE, LONGITUDE

PROFILE = "archive_v2"
# Le journal distingue les profils météo dans le champ direction.
WEATHER_JOB = {"source": "open-meteo", "airport": "CDG", "direction": f"weather:{PROFILE}"}


def weather_key(day):
    return {
        "source": "open-meteo",
        "target_date_str": day,
        "params.latitude": LATITUDE,
        "params.longitude": LONGITUDE,
        "collection_profile": PROFILE,
    }


def weather_is_complete(db, day):
    """Une journée réussie doit correspondre à un seul document Bronze."""
    log_key = {**WEATHER_JOB, "target_date_str": day}
    log = db.ingestion_logs.find_one(log_key, {"status": 1}) or {}
    succeeded = log.get("status") == "SUCCESS"
    count = db.bronze_weather.count_documents(weather_key(day))
    if count > 1 or (succeeded and count != 1):
        raise RuntimeError(f"{day} : incohérence entre suivi et Bronze")
    return succeeded


def ensure_index(db):
    db.bronze_weather.create_index(
        [(field, 1) for field in weather_key("")],
        unique=True,
        name="unique_weather_profile",
        partialFilterExpression={"collection_profile": {"$exists": True}},
    )


def fingerprint(document):
    raw = dict(document["raw_data"])
    raw.pop("generationtime_ms", None)
    payload = json.dumps(raw, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def store_weather(db, document):
    key = weather_key(document["target_date_str"])
    params = document["params"]
    if (document["source"], params["latitude"], params["longitude"]) != (
        "open-meteo",
        LATITUDE,
        LONGITUDE,
    ):
        raise ValueError("Source ou coordonnées inattendues")
    candidate = {
        **document,
        "airport": "CDG",
        "collection_profile": PROFILE,
        "ingestion_timestamp": datetime.now(timezone.utc),
    }
    digest = fingerprint(candidate)
    result = db.bronze_weather.update_one(key, {"$setOnInsert": candidate}, upsert=True)
    if result.upserted_id is not None:
        return "INSERTED"
    original = db.bronze_weather.find_one(key)
    if fingerprint(original) == digest:
        return "UNCHANGED"
    variant_id = f"{original['_id']}:{digest}"
    db.bronze_weather_variants.update_one(
        {"_id": variant_id},
        {"$setOnInsert": {**candidate, "original_id": original["_id"]}},
        upsert=True,
    )
    return "VARIANT"
