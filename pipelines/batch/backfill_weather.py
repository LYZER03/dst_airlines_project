"""Planifier les journées météo CDG à partir des horaires AF-KLM."""

import argparse
from datetime import date

from pipelines.batch.ingestion_weather import ingest_day
from pipelines.batch.loaders.weather_loader import PROFILE, weather_key
from shared.database import get_mongo_db
from shared.logger import get_logger

logger = get_logger(__name__)


def plan(schedules, target, start=None, end=None):
    query = {
        "source": "airfrance_klm",
        "airport": "CDG",
        "direction": {"$in": ["arrival", "departure"]},
    }
    days = schedules.distinct("target_date_str", query)
    if not days:
        raise ValueError("Aucune date AF-KLM CDG. Vérifier la base source et les filtres.")
    jobs = []
    for day in days:
        if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
            raise ValueError(f"Date AF-KLM invalide : {day!r}")
        if (start and day < start.isoformat()) or (end and day > end.isoformat()):
            continue
        key = {
            "source": "open-meteo",
            "airport": "CDG",
            "direction": f"weather:{PROFILE}",
            "target_date_str": day,
        }
        state = target.ingestion_logs.find_one(key, {"status": 1}) or {}
        count = target.bronze_weather.count_documents(weather_key(day))
        if count > 1 or (state.get("status") == "SUCCESS" and count != 1):
            raise RuntimeError(f"{day} : incohérence entre suivi et Bronze")
        if state.get("status") != "SUCCESS":
            jobs.append(day)
    return sorted(jobs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedules-db", required=True, help="Base source en lecture seule")
    parser.add_argument("--target-db", required=True, help="Doit correspondre à MONGO_DB")
    parser.add_argument("--start-date", type=date.fromisoformat)
    parser.add_argument("--end-date", type=date.fromisoformat)
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit doit être positif")
    if args.start_date and args.end_date and args.start_date > args.end_date:
        parser.error("Période inversée")
    target = get_mongo_db()
    if target.name != args.target_db:
        parser.error("La cible demandée ne correspond pas à MONGO_DB")
    source = target.client[args.schedules_db].bronze_schedules
    pending = plan(source, target, args.start_date, args.end_date)
    jobs = pending[: args.limit]
    mode = "EXECUTION" if args.execute else "SIMULATION"
    logger.info(
        "%s | source=%s | cible=%s | en attente=%s | sélection=%s",
        mode,
        args.schedules_db,
        target.name,
        len(pending),
        len(jobs),
    )
    for day in jobs:
        logger.info("PLAN | %s", day)
    if not args.execute:
        return 0
    failed = 0
    for day in jobs:
        try:
            logger.info("%s | %s", day, ingest_day(day))
        except Exception:
            logger.exception("Échec du traitement météo du %s", day)
            failed += 1
    logger.info("Journées en échec : %s", failed)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
