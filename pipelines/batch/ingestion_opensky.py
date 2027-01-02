"""Importer manuellement les exports LFPG. Simulation sans MongoDB par défaut."""

import argparse
import hashlib
import json
import re
from datetime import UTC, date, datetime, time
from pathlib import Path

from pymongo.errors import PyMongoError

from pipelines.batch.bronze.opensky import AIRPORT, FIELDS
from pipelines.batch.bronze.ingestion_tracker import IngestionTracker
from shared.database import get_mongo_db

ROOT = Path.home() / "dst_data" / "opensky"


def validate(path, day, content):
    match = re.fullmatch(
        r"LFPG_(\d{4}-\d{2}-\d{2})_(arrival|departure)_[a-f0-9]{32}\.json", path.name
    )
    if not match or match[1] != day.isoformat():
        raise ValueError("Nom de fichier inattendu")
    direction = match[2]
    doc = json.loads(content)
    key = dict(
        source="opensky", airport=AIRPORT, direction=direction, target_date_str=day.isoformat()
    )
    if not isinstance(doc, dict) or any(doc.get(k) != v for k, v in key.items()):
        raise ValueError("Métadonnées incompatibles avec le nom du fichier")
    begin = int(datetime.combine(day, time.min, tzinfo=UTC).timestamp())
    if doc.get("params") != {"airport": AIRPORT, "begin": begin, "end": begin + 86399}:
        raise ValueError("Fenêtre UTC ou aéroport incorrect")
    extracted = doc.get("extracted_at")
    if not isinstance(extracted, str) or datetime.fromisoformat(extracted).tzinfo is None:
        raise ValueError("Horodatage d'extraction invalide")
    rows = doc.get("raw_data")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Liste de vols vide ou absente")
    unique = {}
    quarantine = []
    rejected_ids = set()
    outside = 0
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or row.get(FIELDS[direction]) != AIRPORT:
            raise ValueError(f"Vol {i} : aéroport incohérent")
        first, last = row.get("firstSeen"), row.get("lastSeen")
        if any(t is not None and (type(t) is not int or t <= 0) for t in (first, last)):
            raise ValueError(f"Vol {i} : horodatage invalide")
        if first is not None and last is not None and first > last:
            raise ValueError(f"Vol {i} : horodatage invalide")
        if not isinstance(row.get("icao24"), str) or not re.fullmatch(
            "[a-fA-F0-9]{6}", row["icao24"]
        ):
            raise ValueError(f"Vol {i} : icao24 invalide")
        if row.get("callsign") is not None and not isinstance(row["callsign"], str):
            raise ValueError(f"Vol {i} : indicatif invalide")
        event = last if direction == "arrival" else first
        outside += int(event is not None and not begin <= event < begin + 86400)
        # L'identité ne dépend ni du nom du fichier ni de l'heure d'export.
        payload = json.dumps([key, row], sort_keys=True, allow_nan=False).encode()
        uid = hashlib.sha256(payload).hexdigest()
        if first is None or last is None:
            if uid in rejected_ids:
                raise ValueError("Doublon en quarantaine")
            rejected_ids.add(uid)
            missing = [k for k in ("firstSeen", "lastSeen") if row.get(k) is None]
            quarantine.append({"index": i, "missing": missing})
            continue
        unique[uid] = row
    if not unique:
        raise ValueError("Aucune observation exploitable")
    if quarantine and (outside or len(unique) + len(quarantine) != len(rows)):
        raise ValueError("Doublon ou hors journée")
    digest = hashlib.sha256(content).hexdigest()
    info = dict(
        **key,
        file_sha256=digest,
        filename=path.name,
        extracted_at=extracted,
        params=doc["params"],
        records=len(rows),
        unique_records=len(unique),
        quarantine=quarantine,
        outside_day=outside,
    )
    return info, unique


def load(db, info, unique):
    tracker = IngestionTracker()
    run = tracker.start(
        source="opensky",
        airport=AIRPORT,
        direction=info["direction"],
        day=info["target_date_str"],
        force=True,
    )
    if run is None:
        raise RuntimeError("Import déjà actif pour cette journée et direction")
    try:
        now = datetime.now(UTC)
        collection = db.bronze_opensky
        query = {"_id": {"$in": list(unique)}}
        existing = {doc["_id"] for doc in collection.find(query, {"_id": 1})}
        docs = [
            {
                "_id": uid,
                "source": "opensky",
                "airport": AIRPORT,
                "direction": info["direction"],
                "target_date_str": info["target_date_str"],
                "file_sha256": info["file_sha256"],
                "ingestion_timestamp": now,
                "raw_data": row,
            }
            for uid, row in unique.items()
            if uid not in existing
        ]
        if docs:
            collection.insert_many(docs, ordered=False)
        stored = collection.count_documents(query)
        if stored != len(unique):
            raise RuntimeError("Import incomplet")
        db.opensky_imports.update_one(
            {"_id": info["file_sha256"]},
            {"$setOnInsert": {**info, "observation_ids": list(unique), "imported_at": now}},
            upsert=True,
        )
        if info["quarantine"]:
            tracker.partial(run, stored, len(docs), len(info["quarantine"]))
        else:
            tracker.success(run, extracted=len(unique), inserted=len(docs), modified=0, stored=stored)
        return len(docs)
    except Exception as error:
        tracker.fail(run, error)
        raise


def archive(path, folder, content):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    dest = folder / path.name
    if path.read_bytes() != content:
        raise RuntimeError("Fichier modifié pendant le traitement")
    try:
        dest.hardlink_to(path)
    except FileExistsError:
        if dest.is_symlink() or dest.read_bytes() != content:
            raise RuntimeError("Conflit d'archive, fichier conservé dans incoming") from None
    path.unlink()


def process(path, day, db):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Fichier ordinaire requis")
    content = path.read_bytes()
    production = db is not None and db.name == "dst_airlines"
    try:
        info, unique = validate(path, day, content)
    except ValueError:
        if production:
            archive(path, ROOT / "failed", content)
        raise
    print(
        f"{info['direction']} | lignes={info['records']} | uniques={len(unique)} | hors_jour={info['outside_day']} | sha256={info['file_sha256']}"
    )
    if info["quarantine"]:
        print(f"PARTIAL | en quarantaine={len(info['quarantine'])}")
    if db is not None:
        inserted = load(db, info, unique)
        print(f"{db.name} | insérés={inserted} | existants={len(unique) - inserted}")
        if production:
            archive(path, ROOT / "processed", content)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True, type=date.fromisoformat)
    parser.add_argument("--target-db", choices=["dst_airlines_test", "dst_airlines"])
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    db = None
    if args.execute:
        if not args.target_db or args.target_db != get_mongo_db().name:
            parser.error("--target-db doit correspondre à MONGO_DB")
        db = get_mongo_db()
    else:
        print("SIMULATION | fichiers locaux uniquement")
    paths = sorted((ROOT / "incoming").glob(f"LFPG_{args.date}_*.json"))
    if not paths:
        print("Aucun export trouvé")
        return 1
    failed = False
    for path in paths:
        try:
            process(path, args.date, db)
        except PyMongoError as error:
            print(path.name, "MongoDB", type(error).__name__)
            failed = True
        except (ValueError, RuntimeError, OSError) as error:
            print(path.name, error)
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
