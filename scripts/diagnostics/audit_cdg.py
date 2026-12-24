"""Audit Bronze CDG en lecture seule. Les candidats OpenSky ne sont pas des liens validés."""

import argparse
import json
import re
from collections import Counter, defaultdict
from datetime import UTC, date, datetime

from shared.database import get_mongo_db


def utc(value):
    try:
        dt = datetime.fromisoformat(value)
        return dt.astimezone(UTC) if dt.utcoffset() is not None else None
    except (ValueError, TypeError):
        return None


def hour_key(dt):
    return dt.strftime("%Y-%m-%dT%H:00")


def weather_hours(db, day):
    hours = Counter()
    for doc in db.bronze_weather.find(
        {
            "source": "open-meteo",
            "airport": "CDG",
            "collection_profile": "archive_v2",
            "target_date_str": day,
        },
        {"raw_data.hourly.time": 1, "raw_data.utc_offset_seconds": 1},
    ):
        raw = doc.get("raw_data") or {}
        if raw.get("utc_offset_seconds") == 0:
            hours.update((raw.get("hourly") or {}).get("time") or [])
    return {f"{day}T{h:02d}:00" for h in range(24) if hours[f"{day}T{h:02d}:00"] == 1}


def audit(db, day, direction, hours, minutes):
    arrival = direction == "arrival"
    side = f"{direction}Information"
    runway = "actualTouchDownTime" if arrival else "actualTakeOffTime"
    seen = "lastSeen" if arrival else "firstSeen"
    query = {"target_date_str": day, "direction": direction}
    sky = defaultdict(list)
    counts = Counter(
        dict.fromkeys(
            [
                "opensky",
                "AFR_numerique",
                "AFR_autre",
                "HOP",
                "documents",
                "multi_segments",
                "segment_absent",
                "segment_ambigu",
                "annules",
                "detournements_signales",
                "horaires_incomplets",
                "retards_calculables",
                "retards_sup_15",
                "meteo_heure_prevue",
                "heure_prevue_hors_jour_UTC",
                "sans_reference_piste",
                "candidats_uniques",
                "ambigus",
                "sans_candidat",
            ],
            0,
        )
    )
    for doc in db.bronze_opensky.find(
        {**query, "source": "opensky", "airport": "LFPG"},
        {"raw_data.callsign": 1, f"raw_data.{seen}": 1},
    ):
        counts["opensky"] += 1
        raw = doc["raw_data"]
        call = (raw.get("callsign") or "").strip().upper()
        match = re.fullmatch(r"AFR([0-9]{1,4})", call)
        if match:
            counts["AFR_numerique"] += 1
            if type(raw.get(seen)) is int:
                sky[int(match[1])].append((doc["_id"], raw[seen]))
        elif call.startswith("AFR"):
            counts["AFR_autre"] += 1
        elif call.startswith("HOP"):
            counts["HOP"] += 1
    links = []
    examples = []
    for doc in db.bronze_schedules.find(
        {**query, "source": "airfrance_klm", "airport": "CDG"}, {"flight_id": 1, "raw_data": 1}
    ):
        counts["documents"] += 1
        raw = doc.get("raw_data") or {}
        legs = raw.get("flightLegs") or []
        counts["multi_segments"] += int(len(legs) > 1)
        options = [
            leg
            for leg in legs
            if (((leg.get(side) or {}).get("airport") or {}).get("code") == "CDG")
        ]
        if len(options) != 1:
            counts["segment_ambigu" if options else "segment_absent"] += 1
            continue
        leg = options[0]
        flags = leg.get("irregularity") or {}
        statuses = {
            leg.get("legStatusPublic"),
            leg.get("publishedStatus"),
            raw.get("flightStatusPublic"),
        }
        if flags.get("cancelled") == "Y" or statuses & {"CANCELLED", "CANCELED"}:
            counts["annules"] += 1
            continue
        if flags.get("diverted") == "Y" or "DIVERTED" in statuses:
            counts["detournements_signales"] += 1
            continue
        times = leg[side].get("times") or {}
        scheduled, actual = utc(times.get("scheduled")), utc(times.get("actual"))
        if scheduled:
            counts["meteo_heure_prevue"] += int(hour_key(scheduled) in hours)
            counts["heure_prevue_hors_jour_UTC"] += int(scheduled.date().isoformat() != day)
        if scheduled and actual:
            delay = (actual - scheduled).total_seconds() / 60
            counts["retards_calculables"] += 1
            counts["retards_sup_15"] += int(delay > 15)
            if str(raw.get("flightNumber")) in ("756", "1000"):
                examples.append(
                    {
                        "id": doc.get("flight_id"),
                        "prevu_utc": scheduled.isoformat(),
                        "reel_utc": actual.isoformat(),
                        "ecart_min": delay,
                    }
                )
        else:
            counts["horaires_incomplets"] += 1
        ref = utc(times.get(runway))
        number = str(raw.get("flightNumber"))
        if not ref:
            counts["sans_reference_piste"] += 1
        matches = []
        if (
            ref
            and (raw.get("airline") or {}).get("code") == "AF"
            and re.fullmatch("[0-9]{1,4}", number)
        ):
            matches = [
                uid
                for uid, stamp in sky.get(int(number), [])
                if abs(stamp - ref.timestamp()) <= minutes * 60
            ]
        links.append(matches)
    usage = Counter(uid for matches in links for uid in matches)
    for matches in links:
        if not matches:
            counts["sans_candidat"] += 1
        elif len(matches) == 1 and usage[matches[0]] == 1:
            counts["candidats_uniques"] += 1
        else:
            counts["ambigus"] += 1
    return {"compteurs": dict(counts), "exemples": examples}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, required=True)
    parser.add_argument("--minutes", type=int, default=15)
    args = parser.parse_args()
    if args.minutes <= 0:
        parser.error("Fenêtre positive requise")
    db = get_mongo_db()
    day = args.date.isoformat()
    hours = weather_hours(db, day)
    result = {
        "base": db.name,
        "date": day,
        "fenetre_minutes": args.minutes,
        "heures_meteo_uniques": len(hours),
    }
    for direction in ("arrival", "departure"):
        result[direction] = audit(db, day, direction, hours, args.minutes)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
