"""Préparer, contrôler et charger uniquement les journées Silver absentes."""

import os
import sys
from datetime import datetime
from pathlib import Path

from bson import BSON
from pymongo import MongoClient

from pipelines.batch.silver.export_reference import export_reference
from pipelines.batch.silver.quality import identity
from pipelines.batch.silver.transform_silver import AF, COLLECTION, persist_test, prepare

SCOPE = {**AF, "target_date_str": {"$gte": "2026-01-01", "$lt": "2027-01-01"}}


def existing(db, day, rows):
    stored = list(db[COLLECTION].find({**AF, "target_date_str": day}))
    if not stored:
        return False
    stamps = {row.get("processed_at") for row in stored}
    if len(stamps) != 1 or not isinstance(next(iter(stamps)), datetime):
        raise ValueError(f"{day} : horodatage Silver incohérent")
    # Même précision BSON que MongoDB, notamment pour les dates en millisecondes.
    expected = {identity(row): BSON.encode(row).decode() for row in rows}
    if len(stored) != len(expected):
        raise ValueError(f"{day} : volume Silver divergent")
    for row in stored:
        content = {k: v for k, v in row.items() if k not in ("_id", "processed_at")}
        reference = expected.pop(identity(content), None)
        if reference is None or reference != BSON.encode(content).decode():
            raise ValueError(f"{day} : contenu Silver divergent")
    return True


def process(db, output: Path):
    if db.name != "dst_silver_test" or db.client.address != ("127.0.0.1", 27018):
        raise ValueError("Copie MongoDB de test requise")
    if not output.is_absolute() or output.suffix != ".json" or not output.parent.is_dir():
        raise ValueError("Destination JSON de test invalide")
    if output.exists() or output.is_symlink():
        raise FileExistsError("Bilan déjà présent")
    days = sorted(db.bronze_schedules.distinct("target_date_str", SCOPE))
    if not days or set(db[COLLECTION].distinct("target_date_str", SCOPE)) - set(days):
        raise ValueError("Périmètre Bronze et Silver incohérent")
    pending = []
    seen = set()
    for day in days:
        rows = prepare(db, day)
        for row in rows:
            uid = row["opensky"]["bronze_id"]
            if uid is not None:
                if uid in seen:
                    raise ValueError("Observation OpenSky réutilisée")
                seen.add(uid)
        if not existing(db, day, rows):
            pending.append(day)

    # Seconde passe sur copie figée pour limiter la mémoire à une journée.
    for day in pending:
        rows = prepare(db, day)
        if not existing(db, day, rows):
            persist_test(db, rows)
    export_reference(db, output)
    print(f"Silver 2026 | jours={len(days)} | absents au départ={len(pending)}")


def main():
    if os.getenv("DST_SILVER_MODE") != "execute-test" or os.getenv("DST_ENV") != "test":
        raise ValueError("Exécution de test non activée")
    if os.getenv("DST_PRODUCTION_ENABLED", "0") != "0":
        raise ValueError("Environnement de production interdit")
    if len(sys.argv) != 2:
        raise ValueError("Destination du bilan obligatoire")
    with MongoClient(
        "mongodb://127.0.0.1:27018/?directConnection=true",
        serverSelectionTimeoutMS=5000,
        tz_aware=True,
    ) as client:
        process(client["dst_silver_test"], Path(sys.argv[1]))


if __name__ == "__main__":
    main()
