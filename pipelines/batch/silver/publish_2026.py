"""First publication of CDG Silver 2026. Run without arguments for a read-only plan."""

import argparse
import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from uuid import uuid4

from bson import BSON
from pymongo import MongoClient

from .flights import KEY
from .transform_silver import AF, COLLECTION, prepare

HOST = ("127.0.0.1", 27017)
DATABASE = "dst_airlines"
SCOPE = {**AF, "target_date_str": {"$gte": "2026-01-01", "$lt": "2027-01-01"}}


def fingerprint(rows):
    # Compare BSON at MongoDB's millisecond precision, independent of cursor order.
    return sorted(
        hashlib.sha256(BSON.encode({
            k: v for k, v in row.items() if k not in ("_id", "processed_at")
        })).digest()
        for row in rows
    )


def plan(db, stage=None):
    days = sorted(db.bronze_schedules.distinct("target_date_str", SCOPE))
    if not days:
        raise ValueError("Aucune journée Bronze 2026")
    counts = Counter(movements=0, eligible=0, delayed=0)
    seen = set()
    digest = hashlib.sha256()
    for day in days:
        rows = prepare(db, day)
        for row in rows:
            uid = row["opensky"]["bronze_id"]
            if uid is not None:
                if uid in seen:
                    raise ValueError("Observation OpenSky réutilisée")
                seen.add(uid)
            counts["movements"] += 1
            counts["eligible"] += int(row["is_eligible"])
            counts["delayed"] += int(row["is_delayed"] == 1)
        for item in fingerprint(rows):
            digest.update(item)
        if stage is not None:
            now = datetime.now(UTC)
            stage.insert_many([{**row, "processed_at": now} for row in rows])
    return dict(days=len(days), **counts, sha256=digest.hexdigest())


def verify(collection, expected):
    days = sorted(collection.distinct("target_date_str", SCOPE))
    digest = hashlib.sha256()
    count = 0
    for day in days:
        rows = list(collection.find({**AF, "target_date_str": day}))
        stamps = {r.get("processed_at") for r in rows}
        if len(stamps) != 1 or not isinstance(next(iter(stamps)), datetime):
            raise ValueError("Horodatage Silver incohérent")
        count += len(rows)
        for item in fingerprint(rows):
            digest.update(item)
    if (len(days) != expected["days"] or count != expected["movements"]
            or count != collection.count_documents({}) or digest.hexdigest() != expected["sha256"]):
        raise ValueError("Contenu Silver différent du plan")


def run(db, publish=None):
    if db.name != DATABASE or db.client.address != HOST:
        raise ValueError("Base de production locale requise")
    report = plan(db)
    if publish is None:
        return dict(report, status="DRY_RUN")
    if publish != report["sha256"]:
        raise ValueError("Plan modifié ou empreinte incorrecte")
    if COLLECTION in db.list_collection_names():
        verify(db[COLLECTION], report)
        return dict(report, status="UNCHANGED")

    # Rename within the same database. Never overwrite an existing collection.
    name = f"silver_staging_{uuid4().hex}"
    stage = db.create_collection(name)
    try:
        stage.create_index([(key, 1) for key in KEY], unique=True)
        if plan(db, stage) != report:
            raise ValueError("Données modifiées pendant la préparation")
        verify(stage, report)
        stage.rename(COLLECTION, dropTarget=False)
    except Exception:
        db.drop_collection(name)
        raise
    return dict(report, status="PUBLISHED")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--publish", metavar="SHA256", help="Empreinte du plan validé")
    args = parser.parse_args()
    with MongoClient(*HOST, directConnection=True, serverSelectionTimeoutMS=5000) as client:
        client.admin.command("ping")
        print(json.dumps(run(client[DATABASE], args.publish), indent=2))


if __name__ == "__main__":
    main()
