"""Rapprochement rétrospectif autour de l'heure réelle de piste en UTC."""

import re
from collections import Counter, defaultdict
from datetime import timedelta

from shared.opensky_manifest import observation_ids

WINDOW = timedelta(minutes=15)


def scopes(row):
    runway_time = row["runway_utc"]
    if runway_time is None or row["exclusion_reason"] not in (None, "missing_times"):
        return set()
    return {
        ((runway_time + offset).date().isoformat(), row["direction"])
        for offset in (-WINDOW, WINDOW)
    }


def read_observations(db, required):
    """Ne retenir que les lots dont les trois preuves Bronze concordent."""
    observations = []
    coverage = {}
    for day, direction in sorted(required):
        query = dict(source="opensky", airport="LFPG", target_date_str=day, direction=direction)
        logs = list(db.ingestion_logs.find(query))
        manifests = list(db.opensky_imports.find(query))
        docs = list(db.bronze_opensky.find(query, {"raw_data": 1, "direction": 1,
                                                  "target_date_str": 1}))
        pair = day, direction
        if not (docs or logs or manifests):
            coverage[pair] = "missing"
            continue
        coverage[pair] = "incomplete"
        if len(logs) != 1 or len(manifests) != 1 or not docs:
            continue
        log, manifest = logs[0], manifests[0]
        try:
            ids = observation_ids(manifest)
        except ValueError:
            continue
        if (
            log.get("status") == "SUCCESS"
            and not manifest.get("quarantine")
            and log.get("stored_records") == len(docs) == len(ids)
            and ids == {doc["_id"] for doc in docs}
        ):
            observations.extend(docs)
            coverage[pair] = "complete"
    return observations, coverage


def _af_number(raw):
    """AFR0756 et AFR756 désignent le même numéro AF."""
    callsign = (raw.get("callsign") or "").strip().upper()
    match = re.fullmatch(r"AFR([0-9]{1,4})", callsign)
    return int(match[1]) if match else None


def candidate_numbers(observations):
    """Limiter la lecture des autres journées aux numéros AF observés."""
    numbers = set()
    for doc in observations:
        number = _af_number(doc["raw_data"])
        if number is not None:
            numbers.add(number)
            numbers.update(str(number).zfill(width) for width in range(1, 5))
    return list(numbers)


def _import_status(required, coverage):
    """Près de minuit, les deux journées doivent être disponibles."""
    states = {coverage.get(pair, "missing") for pair in required}
    if not states:
        return "not_applicable"
    if states == {"missing"}:
        return "missing"
    if states & {"missing", "incomplete"}:
        return "incomplete"
    return next(iter(states))


def attach_opensky(rows, observations, coverage=None):
    index = defaultdict(list)
    provided = {}
    for doc in observations:
        pair = doc["target_date_str"], doc["direction"]
        provided[pair] = "provided"
        raw = doc["raw_data"]
        number = _af_number(raw)
        stamp = raw.get("lastSeen" if doc["direction"] == "arrival" else "firstSeen")
        if number is not None and type(stamp) is int:
            index[pair, number].append((doc, stamp))

    if coverage is None:
        coverage = provided

    # Compter tous les candidats avant d’attribuer une observation à un seul vol.
    usage = Counter()
    links = []
    for row in rows:
        number = str(row["flight_number"])
        runway_time = row["runway_utc"]
        matches = []
        required = scopes(row)
        source = _import_status(required, coverage)
        if row["exclusion_reason"] not in (None, "missing_times"):
            status = "excluded"
        elif not runway_time:
            status = "no_runway_time"
        elif row["airline"] != "AF" or not re.fullmatch(r"[0-9]{1,4}", number):
            status = "unsupported_number"
        else:
            status = "no_candidate"
            for pair in required:
                for doc, stamp in index.get((pair, int(number)), ()):
                    delta = stamp - runway_time.timestamp()
                    if abs(delta) <= WINDOW.total_seconds():
                        matches.append((doc, delta))
                        usage[doc["_id"]] += 1
            if source in ("missing", "incomplete"):
                status = "import_" + source
        links.append((row, source, status, matches))

    for row, source, status, matches in links:
        result = dict.fromkeys(("bronze_id", "callsign", "icao24", "time_delta_seconds"))
        if status == "no_candidate" and matches:
            doc, delta = matches[0]
            if len(matches) == 1 and usage[doc["_id"]] == 1:
                status = "unique_candidate"
                result.update(
                    bronze_id=doc["_id"],
                    callsign=doc["raw_data"]["callsign"].strip().upper(),
                    icao24=doc["raw_data"].get("icao24"),
                    time_delta_seconds=delta,
                )
            else:
                status = "ambiguous"
        row["opensky"] = {
            **result, "match_status": status, "import_status": source,
            "candidate_count": len(matches),
        }
