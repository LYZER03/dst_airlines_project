"""Bilan P1 indépendant pour Gold. Lecture seule de la copie MongoDB de test."""

import argparse
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from pymongo import MongoClient

from .flights import KEY
from .quality import validate
from .transform_silver import AF, COLLECTION, checked_schedules


def build_reference(db):
    if db.name != "dst_silver_test" or db.client.address != ("127.0.0.1", 27018):
        raise ValueError("Copie Silver isolée requise")
    scope = {**AF, "target_date_str": {"$gte": "2026-01-01", "$lt": "2027-01-01"}}
    days = set(db.bronze_schedules.distinct("target_date_str", scope))
    if not days or days != set(db[COLLECTION].distinct("target_date_str", scope)):
        raise ValueError("Journées Bronze et Silver absentes ou différentes")
    report = {}
    seen = set()
    for day in sorted(days):
        docs = checked_schedules(db, day, {field: 1 for field in KEY})
        expected = [tuple(doc[k] for k in KEY) + (doc["_id"],) for doc in docs]
        rows = list(db[COLLECTION].find({**AF, "target_date_str": day}))
        validate(rows, expected)
        stamps = {row.get("processed_at") for row in rows}
        if len(stamps) != 1 or not isinstance(next(iter(stamps)), datetime):
            raise ValueError(f"{day} : lot Silver incomplet")
        for row in rows:
            if row.get("transform_version") != "2026.2":
                raise ValueError(f"{day} : version Silver inattendue")
            uid = row["opensky"].get("bronze_id")
            if uid is not None:
                if uid in seen:
                    raise ValueError("Observation OpenSky réutilisée entre journées")
                seen.add(uid)
        report[day] = dict(Counter(doc["direction"] for doc in docs))
    return report


def export_reference(db, path):
    report = build_reference(db)
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with MongoClient(
        "mongodb://127.0.0.1:27018/?directConnection=true",
        serverSelectionTimeoutMS=5000,
    ) as client:
        export_reference(client["dst_silver_test"], args.output)


if __name__ == "__main__":
    main()
