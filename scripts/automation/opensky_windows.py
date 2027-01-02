"""Plan distant en lecture seule par défaut. Exécution exclusivement depuis Windows."""

import argparse
import hashlib
import json
import logging
import os
import re
import subprocess
import time
from datetime import UTC, date, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from pipelines.batch.bronze.opensky import FIELDS, FlightError, fetch_day
from scripts.diagnostics.check_opensky_flights import save
from shared.opensky_auth import OpenSkyAuth, OpenSkyAuthError

HOST = "dst-airlines"
OPTIONS = ["-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=10"]
COMMAND = (
    "cd /home/ubuntu/dst_airlines_project && "
    "test \"$(git branch --show-current)\" = main && "
    "DST_PRODUCTION_ENABLED={enabled} MONGO_DB=dst_airlines "
    "MONGO_URI='mongodb://127.0.0.1:27017/?directConnection=true' "
    ".venv/bin/python -B -m pipelines.batch.opensky_sync"
)
ROOT = Path.home() / "DST_Airlines_exports" / "opensky"
LOGGER = logging.getLogger("opensky")
BUDGET = 24


def ssh(extra=""):
    command = COMMAND.format(enabled=int(bool(extra)))
    return subprocess.check_output(
        ["ssh", *OPTIONS, HOST, command + extra], encoding="utf-8", timeout=180, stdin=subprocess.DEVNULL
    ).strip()


def transfer(path):
    if path.is_symlink() or not re.fullmatch(
        r"LFPG_\d{4}-\d{2}-\d{2}_(arrival|departure)_[a-f0-9]{32}\.json", path.name
    ):
        raise ValueError("Nom d'export invalide")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    remote = f"{HOST}:/home/ubuntu/dst_data/opensky/.{path.name}.part"
    subprocess.run(["scp", *OPTIONS, str(path), remote], check=True, timeout=120,
                   stdin=subprocess.DEVNULL)
    result = ssh(f" --receive {path.name} {digest}")
    line = result.splitlines()[-1] if result else ""
    ack = re.fullmatch(rf"OK {re.escape(path.name)} [1-9][0-9]*( PARTIAL=[1-9][0-9]*)?", line)
    if not ack:
        raise RuntimeError("Réception non confirmée")
    LOGGER.info("%s", line)
    return bool(ack[1])


def reserve(path, key):
    """Réserver avant l'appel. Budget glissant propre à cette tâche, y compris les échecs."""
    now = time.time()
    history = json.loads(path.read_text()) if path.exists() else []
    history = [(t, k) for t, k in history if t > now - 86400]
    if len(history) >= BUDGET or any(k == key and now - t < 3600 for t, k in history):
        return False
    if history:
        time.sleep(max(0, min(3, history[-1][0] + 3 - now)))
    history.append((time.time(), key))
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(history))
    temp.replace(path)
    return True


def sync(tasks, folder, execute=False, limit=BUDGET):
    auth = OpenSkyAuth()
    failed = 0
    completed = 0
    partial = 0
    deferred = 0
    cooldown = folder / "quota.until"
    attempted = 0
    for index, (day, side, status) in enumerate(tasks):
        parsed = date.fromisoformat(day)
        if str(parsed) != day or parsed >= datetime.now(UTC).date() or side not in FIELDS:
            raise ValueError("Plan incorrect")
        paths = list(folder.glob(f"LFPG_{day}_{side}_*.json"))
        LOGGER.info("%s %s %s exports=%d", day, side, status, len(paths))
        if not execute:
            continue
        if status not in ("missing", "repair") or len(paths) > 1:
            failed += 1
            continue
        if attempted >= limit:
            deferred += len(tasks) - index
            LOGGER.info("Limite atteinte, suite au prochain passage")
            break
        if paths:
            path = paths[0]
            attempted += 1
        elif status == "repair":
            LOGGER.error("Reprise impossible sans export original")
            failed += 1
            continue
        else:
            if cooldown.exists() and float(cooldown.read_text()) > time.time():
                LOGGER.warning("Quota OpenSky en attente")
                failed += 1
                continue
            if not reserve(folder / "requests-24h.log", f"{day}/{side}"):
                LOGGER.info("Collecte différée par le budget ou le délai de reprise")
                deferred += 1
                continue
            attempted += 1
            try:
                document = fetch_day(parsed, side, auth)
            except FlightError as error:
                if error.status == 429:
                    cooldown.write_text(str(time.time() + (error.retry_after or 86400)))
                if error.status != 404:
                    raise
                LOGGER.warning("Données indisponibles pour %s %s", day, side)
                failed += 1
                continue
            path = save(document, folder)
        try:
            is_partial = transfer(path)
        except subprocess.CalledProcessError as error:
            if error.returncode == 255 or error.cmd[0] == "scp":
                raise
            LOGGER.error("Import distant refusé pour %s %s", day, side)
            failed += 1
            continue
        if is_partial:
            partial += 1
        else:
            completed += 1
    LOGGER.info("Plan=%d confirmés=%d partiels=%d différés=%d erreurs=%d",
                len(tasks), completed, partial, deferred, failed)
    return int(bool(failed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--scheduled", action="store_true")
    parser.add_argument("--limit", type=int, choices=range(1, BUDGET + 1), default=BUDGET)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if not args.execute:
        return sync(json.loads(ssh()), ROOT)
    import msvcrt

    ROOT.mkdir(parents=True, exist_ok=True)
    with (ROOT / "sync.lock").open("a+b") as lock:
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        handler = RotatingFileHandler(ROOT / "sync.log", maxBytes=500000, backupCount=4,
                                      encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        LOGGER.addHandler(handler)
        try:
            if args.scheduled:
                branch = subprocess.check_output(["git", "branch", "--show-current"], text=True)
                if branch.strip() != "main":
                    raise RuntimeError("Branche locale différente de main")
            elif os.environ.get("DST_PRODUCTION_ENABLED") != "1":
                raise RuntimeError("Activation explicite requise")
            return sync(json.loads(ssh()), ROOT, True, args.limit)
        except (OpenSkyAuthError, FlightError) as error:
            LOGGER.error("%s", error)
        except Exception as error:
            LOGGER.error("Interruption %s", type(error).__name__)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
