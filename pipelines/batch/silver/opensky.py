"""Rapprochement rétrospectif autour de l'heure réelle de piste en UTC."""

import re
from collections import Counter, defaultdict
from datetime import timedelta

WINDOW = timedelta(minutes=15)


def scopes(row):
    ref = row["runway_utc"]
    if ref is None or row["exclusion_reason"] not in (None, "missing_times"):
        return set()
    return {
        ((ref + offset).date().isoformat(), row["direction"])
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
        ids = manifest.get("observation_ids") or []
        if (
            log.get("status") == "SUCCESS"
            and log.get("stored_records") == len(docs) == manifest.get("unique_records")
            and len(ids) == len(docs)
            and set(ids) == {doc["_id"] for doc in docs}
        ):
            observations.extend(docs)
            coverage[pair] = "complete"
    return observations, coverage


def candidate_numbers(observations):
    """Limiter la lecture des autres journées aux numéros AF observés."""
    numbers = set()
    for doc in observations:
        call = (doc["raw_data"].get("callsign") or "").strip().upper()
        match = re.fullmatch(r"AFR([0-9]{1,4})", call)
        if match:
            number = int(match[1])
            numbers.add(number)
            numbers.update(str(number).zfill(width) for width in range(1, 5))
    return list(numbers)


def attach_opensky(rows, observations, coverage=None):
    index = defaultdict(list)
    available = set()
    for doc in observations:
        pair = doc["target_date_str"], doc["direction"]
        available.add(pair)
        raw = doc["raw_data"]
        call = (raw.get("callsign") or "").strip().upper()
        match = re.fullmatch(r"AFR([0-9]{1,4})", call)
        stamp = raw.get("lastSeen" if pair[1] == "arrival" else "firstSeen")
        if match and type(stamp) is int:
            index[pair, int(match[1])].append((doc, stamp))

    usage = Counter()
    links = []
    for row in rows:
        number = str(row["flight_number"])
        ref = row["runway_utc"]
        matches = []
        required = scopes(row)
        if coverage is None:
            # Entrées en mémoire sans journaux : disponibilité seulement.
            states = {"provided" if pair in available else "missing" for pair in required}
        else:
            states = {coverage.get(pair, "missing") for pair in required}
        if not states:
            source = "not_applicable"
        elif states == {"missing"}:
            source = "missing"
        elif states & {"missing", "incomplete"}:
            source = "incomplete"
        else:
            source = next(iter(states))
        if row["exclusion_reason"] not in (None, "missing_times"):
            status = "excluded"
        elif not ref:
            status = "no_runway_time"
        elif row["airline"] != "AF" or not re.fullmatch(r"[0-9]{1,4}", number):
            status = "unsupported_number"
        else:
            status = "no_candidate"
            for pair in required:
                for doc, stamp in index[pair, int(number)]:
                    delta = stamp - ref.timestamp()
                    if abs(delta) <= WINDOW.total_seconds():
                        matches.append((doc, delta))
                        usage[doc["_id"]] += 1
            if source in ("missing", "incomplete"):
                status = "import_" + source
        links.append((row, source, status, matches))

    for row, source, status, matches in links:
        result = dict.fromkeys(("bronze_id", "callsign", "icao24", "time_delta_seconds"))
        if status == "no_candidate" and matches:
            if len(matches) == 1 and usage[matches[0][0]["_id"]] == 1:
                doc, delta = matches[0]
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
