"""Collecte Open-Meteo CDG pour une journée UTC. Simulation par défaut."""

import argparse
from datetime import date

from pipelines.batch.extractors.open_meteo import fetch_day
from pipelines.batch.ingestion_tracker import IngestionTracker
from pipelines.batch.loaders.weather_loader import PROFILE, ensure_index, store_weather, weather_key
from shared.database import get_mongo_db
from shared.logger import get_logger

logger = get_logger(__name__)


def ingest_day(day: str, force: bool = False):
    day = date.fromisoformat(day).isoformat()
    db = get_mongo_db()
    ensure_index(db)
    tracker = IngestionTracker()
    key = weather_key(day)
    # Le tracker historique utilise direction comme dimension du traitement.
    direction = f"weather:{PROFILE}"
    run = tracker.start(
        source="open-meteo", airport="CDG", direction=direction, day=day, force=force
    )
    if run is None:
        state = (
            tracker.collection.find_one(
                {
                    "source": "open-meteo",
                    "airport": "CDG",
                    "direction": direction,
                    "target_date_str": day,
                }
            )
            or {}
        )
        if state.get("status") != "SUCCESS" or db.bronze_weather.count_documents(key) != 1:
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
            run_id=run,
            extracted=1,
            inserted=int(status == "INSERTED"),
            modified=0,
            stored=db.bronze_weather.count_documents(key),
        )
        return status
    except Exception as error:
        tracker.fail(run, error)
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
