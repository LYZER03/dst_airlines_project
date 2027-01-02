"""Réconciliation LFPG sur AWS, sans accès à l'API OpenSky."""

import argparse
import hashlib
import json
import os
import re
import subprocess
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from pipelines.batch.ingestion_opensky import ROOT, archive, load, validate
from pipelines.batch.bronze.ingestion_tracker import LOCK_TIMEOUT_MINUTES
from shared.database import get_mongo_db
from shared.opensky_manifest import observation_ids

DIRECTIONS = ("arrival", "departure")
SKY = {"source": "opensky", "airport": "LFPG"}
AF = {"source": "airfrance_klm", "airport": "CDG"}
NAME = re.compile(r"LFPG_(\d{4}-\d{2}-\d{2})_(arrival|departure)_[a-f0-9]{32}\.json")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def key(doc):
    return doc["target_date_str"], doc["direction"]


def state(log, manifests, ids, now):
    if log and log["status"] == "RUNNING":
        started = log["started_at"].replace(tzinfo=UTC)
        if now - started < timedelta(minutes=LOCK_TIMEOUT_MINUTES):
            return "busy"
    if len(manifests) > 1:
        return "conflict"
    if manifests:
        try:
            expected = observation_ids(manifests[0])
        except ValueError:
            return "conflict"
        if ids - expected:
            return "conflict"
        rejected = len(manifests[0].get("quarantine", []))
        if (ids == expected and log and log["status"] == ("PARTIAL" if rejected else "SUCCESS")
                and log.get("rejected_records", 0) == rejected
                and log.get("stored_records") == len(ids)):
            return "done"
        return "repair"
    if ids or (log and log["status"] in ("SUCCESS", "PARTIAL")):
        return "repair"
    return "missing"


def plan(db, now, only=None):
    """J-1 en priorité, puis dates historiques, une direction à la fois."""
    scope = dict(SKY)
    schedules = dict(AF)
    if only:
        scope.update(target_date_str=only[0], direction=only[1])
        schedules.update(target_date_str=only[0])
    today = now.date()
    days = db.bronze_schedules.distinct("target_date_str", schedules)
    targets = {(d, side) for d in days if date.fromisoformat(d) < today
               for side in DIRECTIONS if not only or side == only[1]}
    logs = {key(x): x for x in db.ingestion_logs.find(scope)}
    manifests = defaultdict(list)
    for row in db.opensky_imports.find(scope):
        manifests[key(row)].append(row)
    observations = defaultdict(set)
    for row in db.bronze_opensky.find(scope, {"target_date_str": 1, "direction": 1}):
        observations[key(row)].add(row["_id"])
    yesterday = str(today - timedelta(days=1))
    result = []
    for pair in sorted(targets, key=lambda x: (x[0] != yesterday, x)):
        status = state(logs.get(pair), manifests[pair], observations[pair], now)
        if status == "done" and not only and any((ROOT / "pending").glob(
            f"LFPG_{pair[0]}_{pair[1]}_*.json"
        )):
            status = "repair"
        if status != "done":
            result.append([*pair, status])
    return result


def accept(db, name, digest, content, now):
    match = NAME.fullmatch(name)
    require(match and hashlib.sha256(content).hexdigest() == digest, "Nom ou SHA256 incorrect")
    day, side = match.groups()
    pair = day, side
    info, rows = validate(Path(name), date.fromisoformat(day), content)
    rejected = len(info["quarantine"])
    require(not info["outside_day"] and len(rows) + rejected == info["records"], "Doublon ou hors journée")
    require(db.bronze_schedules.find_one({**AF, "target_date_str": day}, {"_id": 1})
            and date.fromisoformat(day) < now.date(), "Date AF-KLM non éligible")
    scope = dict(SKY, target_date_str=day, direction=side)
    manifests = list(db.opensky_imports.find(scope))
    ids = {x["_id"] for x in db.bronze_opensky.find(scope, {"_id": 1})}
    log = db.ingestion_logs.find_one(scope)
    status = state(log, manifests, ids, now)
    require(status not in ("busy", "conflict"), status)
    if manifests:
        require(manifests[0]["_id"] == digest and set(manifests[0]["observation_ids"]) == set(rows),
                "Manifeste différent")
    require(ids.issubset(rows), "Observations divergentes")
    if status == "repair" and not manifests:
        require(not db.bronze_opensky.find_one({**scope, "file_sha256": {"$ne": digest}}),
                "Reprise avec un autre fichier")
        require(ids or not log or log["status"] not in ("SUCCESS", "PARTIAL"), "Import sans preuve")
    if status != "done":
        load(db, info, rows)
    require(not plan(db, now, pair), "Contrôle après import en échec")
    return len(rows), rejected


def receive(db, name, digest):
    require(NAME.fullmatch(name) and re.fullmatch("[0-9a-f]{64}", digest), "Arguments invalides")
    path = ROOT / ("." + name + ".part")
    dest = ROOT / "processed" / name
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= 16_000_000,
            "Transfert invalide")
    content = path.read_bytes()
    require(not dest.is_symlink() and (not dest.exists() or dest.read_bytes() == content),
            "Conflit d'archive")
    require(hashlib.sha256(content).hexdigest() == digest, "Transfert endommagé")
    pending = ROOT / "pending" / name
    pending.parent.mkdir(mode=0o700, exist_ok=True)
    require(not pending.is_symlink() and (not pending.exists() or pending.read_bytes() == content),
            "Conflit de reprise")
    path.replace(pending)
    count, rejected = accept(db, name, digest, content, datetime.now(UTC))
    archive(pending, dest.parent, content)
    require(dest.read_bytes() == content, "Archive incorrecte")
    suffix = f" PARTIAL={rejected}" if rejected else ""
    print(f"OK {name} {count}{suffix}")


def main():
    import fcntl

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receive", nargs=2, metavar=("NAME", "SHA256"))
    args = parser.parse_args()
    if args.receive:
        require(os.getenv("DST_PRODUCTION_ENABLED") == "1", "Production non autorisée")
    db = get_mongo_db()
    require(db.name == "dst_airlines" and db.client.address == ("127.0.0.1", 27017),
            "Cible MongoDB incorrecte")
    lock = Path.home() / "dst_airlines_project/logs/afklm.lock"
    with lock.open("rb") as fd:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        inspect = subprocess.check_output(["docker", "inspect", "dst_mongodb"])
        container = json.loads(inspect)[0]
        require(container["NetworkSettings"]["Ports"]["27017/tcp"] ==
                [{"HostIp": "127.0.0.1", "HostPort": "27017"}], "Port incorrect")
        require(container["State"]["Health"]["Status"] == "healthy" and any(
            m["Destination"] == "/data/db" and m.get("Name") == "dst_mongodb_data"
            for m in container["Mounts"]), "Vérifier MongoDB")
        if args.receive:
            receive(db, *args.receive)
        else:
            print(json.dumps(plan(db, datetime.now(UTC))))


if __name__ == "__main__":
    main()
