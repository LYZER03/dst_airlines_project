"""Lecture des preuves OpenSky locales. Aucun import de module d'ingestion."""

import hashlib
import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from shared.opensky_manifest import observation_ids


def check_pair(db, root: Path, day: str, side: str) -> str:
    scope = dict(source="opensky", airport="LFPG", target_date_str=day, direction=side)
    logs = list(db.ingestion_logs.find(scope, {"status": 1, "stored_records": 1}))
    manifests = list(db.opensky_imports.find(scope))
    if len(logs) > 1 or len(manifests) > 1:
        return "doublon"
    if not logs or logs[0].get("status") not in ("SUCCESS", "PARTIAL"):
        return "journal_absent_ou_incomplet"
    if not manifests:
        return "manifeste_absent"
    item = manifests[0]
    try:
        expected = observation_ids(item)
    except ValueError as error:
        return str(error)
    if len(expected) != logs[0].get("stored_records"):
        return "volume_incoherent"
    digest = item.get("file_sha256")
    if not digest or item.get("_id") != digest:
        return "empreinte_incoherente"
    actual = set()
    for doc in db.bronze_opensky.find(scope, {"_id": 1, "file_sha256": 1}):
        if doc.get("file_sha256") != digest:
            return "source_incoherente"
        actual.add(doc["_id"])
    if actual != expected:
        return "identites_divergentes"
    name = item.get("filename")
    prefix = f"LFPG_{day}_{side}_"
    if not isinstance(name, str) or not re.fullmatch(prefix + r"[a-f0-9]{32}\.json", name):
        return "nom_invalide"
    archive = root / "processed" / name
    if archive.is_symlink() or not archive.is_file():
        return "archive_absente"
    with archive.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            return "archive_divergente"
    pending = root / "pending"
    if pending.exists() and any(p.name.startswith(prefix) and p.name.endswith(".json")
                                for p in pending.iterdir()):
        return "reprise_en_attente"
    if logs[0]["status"] == "PARTIAL" or item.get("quarantine"):
        return "import_partiel"
    return "ok"


def audit(db, root: Path, before: date) -> int:
    scope = {"source": "airfrance_klm", "airport": "CDG"}
    days = set()
    for value in db.bronze_schedules.distinct("target_date_str", scope):
        if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
            raise ValueError("Date AF-KLM invalide")
        if date.fromisoformat(value) < before:
            days.add(value)
    if not days:
        raise ValueError("Aucune journée AF-KLM passée à contrôler")
    errors = 0
    for day in sorted(days):
        for side in ("arrival", "departure"):
            status = check_pair(db, root, day, side)
            if status != "ok":
                errors += 1
                print(day, side, status)
    print(f"LFPG | jours={len(days)} | couples={2 * len(days)} | anomalies={errors}")
    return int(errors > 0)


def main() -> int:
    import fcntl

    from pymongo import MongoClient

    before = date.fromisoformat(sys.argv[1])
    if before > datetime.now(UTC).date():
        raise ValueError("Borne future interdite")
    home = Path.home()
    lock = home / "dst_airlines_project/logs/afklm.lock"
    with lock.open("rb") as fd:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        with MongoClient(
            "mongodb://127.0.0.1:27017/?directConnection=true",
            serverSelectionTimeoutMS=5000, socketTimeoutMS=30000,
        ) as client:
            return audit(client["dst_airlines"], home / "dst_data/opensky", before)


if __name__ == "__main__":
    raise SystemExit(main())
