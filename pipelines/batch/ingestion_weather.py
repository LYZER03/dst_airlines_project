"""Collecte Open-Meteo CDG pour une journée UTC. Simulation par défaut."""

import argparse
from datetime import date

from pipelines.batch.bronze.open_meteo import fetch_day
from pipelines.batch.bronze.ingestion_tracker import IngestionTracker
from pipelines.batch.bronze.weather_loader import (
    PROFILE,
    WEATHER_JOB,
    ensure_index,
    store_weather,
    weather_is_complete,
    weather_key,
)
from shared.database import get_mongo_db
from shared.logger import get_logger

logger = get_logger(__name__)


def ingest_day(day: str, force: bool = False):
    day = date.fromisoformat(day).isoformat()
    db = get_mongo_db()
    ensure_index(db)
    tracker = IngestionTracker()
    run_id = tracker.start(**WEATHER_JOB, day=day, force=force)
    if run_id is None:
        if not weather_is_complete(db, day):
            raise RuntimeError("Traitement actif ou incohérence entre logs et Bronze")
        return "SKIPPED"

    try:
        document = fetch_day(day)
        if document["target_date_str"] != day:
            raise ValueError("Date inattendue")
        status = store_weather(db, document)
        if status == "VARIANT":
            logger.warning("%s | Variante à examiner dans bronze_weather_variants", day)
        tracker.success(
            run_id=run_id,
            extracted=1,
            inserted=int(status == "INSERTED"),
            modified=0,
            stored=db.bronze_weather.count_documents(weather_key(day)),
        )
        return status
    except Exception as error:
        tracker.fail(run_id, error)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--force", action="store_true", help="Relire la source sans écraser Bronze")
    args = parser.parse_args()
    day = args.date.isoformat()
    if not args.execute:
        print(f"SIMULATION | CDG | {day} UTC | {PROFILE} | aucun accès MongoDB ou API")
        return
    logger.info("%s | %s", day, ingest_day(day, args.force))


if __name__ == "__main__":
    main()
