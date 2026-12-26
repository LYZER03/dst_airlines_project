"""Diagnostic manuel LFPG. Export facultatif sous le profil utilisateur."""

import argparse
import json
from datetime import date
from pathlib import Path
from uuid import uuid4

from pipelines.batch.extractors.opensky import AIRPORT, FIELDS, FlightError, fetch_day
from shared.opensky_auth import OpenSkyAuth, OpenSkyAuthError


def save(document, folder):
    folder.mkdir(parents=True, exist_ok=True)
    name = f"LFPG_{document['target_date_str']}_{document['direction']}_{uuid4().hex}.json"
    path = folder / name
    temp = path.with_suffix(".tmp")
    try:
        temp.write_text(json.dumps(document, allow_nan=False), encoding="utf-8")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", required=True, type=date.fromisoformat)
    parser.add_argument("--direction", choices=tuple(FIELDS))
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()
    auth = OpenSkyAuth()
    failed = False
    for direction in [args.direction] if args.direction else FIELDS:
        try:
            doc = fetch_day(args.date, direction, auth)
            rows = doc["raw_data"]
            callsigns = [(f.get("callsign") or "").strip().upper() for f in rows]
            matching = sum(f.get(FIELDS[direction]) == AIRPORT for f in rows)
            afr = sum(c.startswith("AFR") for c in callsigns)
            print(
                f"{args.date} | {direction} | HTTP 200 | vols={len(rows)} | LFPG={matching} | AFR={afr} | sans_indicatif={callsigns.count('')}"
            )
            if args.save:
                print("Export", save(doc, Path.home() / "DST_Airlines_exports" / "opensky"))
        except (OpenSkyAuthError, OSError, ValueError) as error:
            print(direction, error)
            return 1
        except FlightError as error:
            print(direction, error)
            failed = True
            if error.status in (401, 403, 429):
                break
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
