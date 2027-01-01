"""Transformation 2026 sans connexion ni écriture automatique."""

from collections import Counter
from datetime import UTC, date, datetime

from .flights import KEY, normalize
from .opensky import attach_opensky, candidate_numbers, read_observations, scopes
from .quality import identity, validate
from .weather import attach_weather, index_weather

COLLECTION = "silver_movements"
AF = {"source": "airfrance_klm", "airport": "CDG"}
SCOPE = {**AF, "target_date_str": {"$gte": "2026-01-01", "$lt": "2027-01-01"}}
DIRECTIONS = ("arrival", "departure")


def transform(schedules, weather, observations):
    rows = [normalize(doc) for doc in schedules]
    return enrich(rows, weather, observations)


def enrich(rows, weather, observations, coverage=None, neighbors=()):
    expected = [identity(row) for row in rows]
    days = index_weather(weather)
    for row in rows:
        row["transform_version"] = "2026.2"
        attach_weather(row, days)
    attach_opensky([*rows, *neighbors], observations, coverage)
    validate(rows, expected)
    return rows


def checked_schedules(db, day, projection=None):
    parsed_day = date.fromisoformat(day)
    if parsed_day.year != 2026 or parsed_day.isoformat() != day:
        raise ValueError("Date attendue au format AAAA-MM-JJ en 2026")
    scope = {**AF, "target_date_str": day}
    docs = list(db.bronze_schedules.find(scope, projection))
    counts = Counter(doc["direction"] for doc in docs)
    if set(counts) != set(DIRECTIONS):
        raise ValueError(f"{day} : directions AF-KLM incomplètes ou invalides")
    for direction in DIRECTIONS:
        logs = list(db.ingestion_logs.find({**scope, "direction": direction}))
        if (
            len(logs) != 1
            or logs[0].get("status") != "SUCCESS"
            or logs[0].get("stored_records") != counts[direction]
        ):
            raise ValueError(f"{day} / {direction} : journal AF-KLM incohérent")
    return docs


def _bronze_identities(schedules):
    return [tuple(doc[field] for field in KEY) + (doc["_id"],) for doc in schedules]


def read_verified_day(db, day):
    """Relier chaque mouvement Silver à sa source Bronze et compter les deux directions."""
    schedules = checked_schedules(db, day, {field: 1 for field in KEY})
    movements = list(db[COLLECTION].find({**AF, "target_date_str": day}))
    validate(movements, _bronze_identities(schedules))
    counts = dict(Counter(doc["direction"] for doc in schedules))
    return movements, counts


def overlapping_rows(db, day, required, numbers):
    """Inclure les concurrents d'autres journées sans les écrire dans le lot du jour."""
    if not numbers:
        return
    # Un retard peut décaler la piste au-delà de J+1. Ne pas supposer une durée maximale.
    query = {
        **AF,
        "target_date_str": {"$gte": "2026-01-01", "$lte": "2026-12-31", "$ne": day},
        "raw_data.airline.code": "AF",
        "raw_data.flightNumber": {"$in": numbers},
    }
    fields = {field: 1 for field in KEY}
    for path in ("airline.code", "flightNumber", "flightStatusPublic", "flightLegs"):
        fields["raw_data." + path] = 1
    for doc in db.bronze_schedules.find(query, fields):
        row = normalize(doc)
        if scopes(row) & required:
            yield row


def prepare(db, day):
    """Préparer une journée complète en lecture seule."""
    rows = [normalize(doc) for doc in checked_schedules(db, day)]
    dates = sorted({
        row["scheduled_utc"].date().isoformat() for row in rows if row["scheduled_utc"]
    })
    weather = db.bronze_weather.find({
        "source": "open-meteo", "airport": "CDG", "collection_profile": "archive_v2",
        "target_date_str": {"$in": dates},
    })
    required = {pair for row in rows for pair in scopes(row)}
    observations, coverage = read_observations(db, required)
    neighbors = overlapping_rows(db, day, required, candidate_numbers(observations))
    return enrich(rows, weather, observations, coverage, neighbors)


def persist_test(db, rows):
    """Comparer le lot à Bronze avant toute création d'index ou écriture."""
    if db.name != "dst_silver_test" or db.client.address != ("127.0.0.1", 27018):
        raise ValueError("Base de test Silver isolée requise")
    days = {row["target_date_str"] for row in rows}
    if len(days) != 1:
        raise ValueError("Une journée Silver complète est requise")
    docs = checked_schedules(db, days.pop(), {field: 1 for field in KEY})
    validate(rows, _bronze_identities(docs))
    collection = db[COLLECTION]
    collection.create_index([(key, 1) for key in KEY], unique=True)
    now = datetime.now(UTC)
    for row in rows:
        key = {field: row[field] for field in KEY}
        collection.replace_one(key, {**row, "processed_at": now}, upsert=True)
