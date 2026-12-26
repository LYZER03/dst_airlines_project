"""Étape 17. Lecture seule de bronze_weather, sans appel fournisseur."""
import json
from collections import Counter, defaultdict

from shared.database import get_mongo_db


def audit(collection):
    groups = defaultdict(list)
    profiles = Counter()
    hours = Counter()
    keys = Counter()
    for doc in collection.find({}, {"target_date_str": 1, "airport": 1, "source": 1,
                                    "params.latitude": 1, "params.longitude": 1,
                                    "raw_data.timezone": 1, "raw_data.hourly": 1,
                                    "raw_data.hourly_units": 1}):
        day = doc.get("target_date_str")
        raw = doc.get("raw_data") or {}
        params = doc.get("params") or {}
        lat, lon = params.get("latitude"), params.get("longitude")
        source, airport = doc.get("source"), doc.get("airport")
        profiles[source, airport, lat, lon, raw.get("timezone")] += 1
        keys[day, source, lat, lon] += 1
        times = (raw.get("hourly") or {}).get("time")
        hours[len(times) if isinstance(times, list) else 0] += 1
        groups[day].append((str(doc["_id"]), source, airport, lat, lon, raw))

    repeated = []
    for day, docs in groups.items():
        if len(docs) < 2:
            continue
        first = docs[0][-1]
        for identifier, source, airport, lat, lon, raw in docs:
            repeated.append({
                "date": day, "id": identifier, "reference": docs[0][0],
                "source": source, "airport": airport, "latitude": lat, "longitude": lon,
                "timezone": raw.get("timezone"),
                "equal_to_reference": {
                    k: raw[k] == first[k] if raw.get(k) and first.get(k) else None
                    for k in ("hourly", "hourly_units")
                },
            })
    return {
        "documents": sum(hours.values()),
        "distinct_dates": len(groups.keys() - {None}),
        "missing_dates": len(groups.get(None, [])),
        "profiles": [
            dict(source=s, airport=a, latitude=x, longitude=y, timezone=z, count=n)
            for (s, a, x, y, z), n in profiles.items()
        ],
        "hours_per_document": dict(hours),
        "repeated_keys": [
            dict(date=d, source=s, latitude=x, longitude=y, count=n)
            for (d, s, x, y), n in keys.items() if n > 1
        ],
        "repeated_dates": repeated,
        "indexes": collection.index_information(),
    }


if __name__ == "__main__":
    print(json.dumps(audit(get_mongo_db()["bronze_weather"]), default=str, indent=2))
