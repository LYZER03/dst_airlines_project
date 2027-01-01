"""Audit en lecture seule des dates AF-KLM à CDG. Aucun appel fournisseur."""

import argparse
import json
from collections import Counter
from datetime import date

from pipelines.batch.silver.flights import utc
from scripts.diagnostics.audit_cdg import audit, weather_hours
from shared.database import get_mongo_db

DIRECTIONS = ("arrival", "departure")
BUCKETS = (
    "segment_absent",
    "segment_ambigu",
    "terrestres",
    "2C_a_verifier",
    "annules",
    "detournements_signales",
    "horaires_incomplets",
    "retards_calculables",
)
METRICS = (
    *BUCKETS,
    "documents",
    "retards_sup_15",
    "cibles_avec_heure_meteo",
    "heure_prevue_hors_jour_UTC",
)


def describe(doc, legs):
    side = doc["direction"] + "Information"
    records = []
    for leg in legs:
        dep = leg.get("departureInformation") or {}
        arr = leg.get("arrivalInformation") or {}
        times = leg[side].get("times") or {}
        row = {
            "trajet": [(x.get("airport") or {}).get("code") for x in (dep, arr)],
            "statut": leg.get("publishedStatus") or leg.get("legStatusPublic"),
            "annule": (leg.get("irregularity") or {}).get("cancelled"),
            "immat": (leg.get("aircraft") or {}).get("registration"),
        }
        for name in ("scheduled", "actual"):
            value = utc(times.get(name))
            row[name] = value.isoformat() if value else None
        records.append(row)
    return {
        "date": doc["target_date_str"],
        "id": doc.get("flight_id"),
        "direction": doc["direction"],
        "segments": records,
    }


def report(db, details=False):
    base = {"source": "airfrance_klm", "airport": "CDG"}
    dates = []
    for value in db.bronze_schedules.distinct("target_date_str", base):
        if not isinstance(value, str):
            continue
        try:
            if date.fromisoformat(value).isoformat() == value:
                dates.append(value)
        except ValueError:
            continue
    total = db.bronze_schedules.count_documents(base)
    totals = {d: Counter() for d in DIRECTIONS}
    daily = []
    anomalies = []
    review = []
    extra = 0

    def inspect(doc, legs):
        nonlocal extra
        extra += max(0, len(legs) - 1)
        if details:
            review.append(describe(doc, legs))

    for day in sorted(dates):
        hours = weather_hours(db, day)
        item = {"date": day, "heures_meteo": len(hours)}
        for direction in DIRECTIONS:
            c = audit(db, day, direction, hours, 15, review=inspect)["compteurs"]
            totals[direction].update({k: c[k] for k in METRICS})
            item[direction] = c["documents"]
            item["cibles"] = item.get("cibles", 0) + c["retards_calculables"]
            item["opensky_" + direction] = c["opensky"]
            state = (
                db.ingestion_logs.find_one(
                    {**base, "direction": direction, "target_date_str": day},
                    {"status": 1, "stored_records": 1},
                )
                or {}
            )
            if (
                not c["documents"]
                or state.get("status") != "SUCCESS"
                or state.get("stored_records") != c["documents"]
            ):
                anomalies.append(
                    [
                        day,
                        direction,
                        state.get("status"),
                        state.get("stored_records"),
                        c["documents"],
                    ]
                )
        daily.append(item)
    overall = Counter()
    for c in totals.values():
        overall.update(c)
    result = {
        "documents_cdg": total,
        "dates": len(daily),
        "hors_date_ou_direction": total - overall["documents"],
        "segments_cdg": overall["documents"] - overall["segment_absent"] + extra,
        "segments_supplementaires": extra,
        "ecart_classification": overall["documents"] - sum(overall[k] for k in BUCKETS),
        "total": dict(overall),
        "par_direction": totals,
        "jours": daily,
        "suivi_af_a_verifier": anomalies,
    }
    if details:
        result["a_examiner"] = review
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--details", action="store_true", help="Afficher les segments absents ou ambigus"
    )
    args = parser.parse_args()
    db = get_mongo_db()
    print(json.dumps({"base": db.name, **report(db, args.details)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
