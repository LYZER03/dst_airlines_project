"""Pipeline Bronze avec suivi des exécutions et backfill."""

import argparse

from datetime import date, timedelta

from pipelines.batch.bronze.airfrance_klm import AirFranceKLM
from pipelines.batch.bronze.ingestion_tracker import IngestionTracker

from pipelines.batch.bronze.mongo_loader import (
    create_unique_index,
    bulk_upsert
)

from shared.config import AIRPORT_IATA
from shared.database import get_mongo_db
from shared.logger import get_logger
from shared.quota_manager import QuotaExceeded
from shared.exceptions import NoDataError, OutOfRangeError

logger = get_logger(__name__)

COLLECTION = "bronze_schedules"

UNIQUE_FIELDS = [
    "source",
    "airport",
    "direction",
    "target_date_str",
    "flight_id"
]


DIRECTIONS = ("arrival", "departure")


def _check_existing(tracker, collection, key):
    state = tracker.collection.find_one(key) or {}
    status = state.get("status")
    day, direction = key["target_date_str"], key["direction"]
    if status in ("NO_DATA", "OUT_OF_RANGE"):
        logger.warning("SKIP | %s | %s | %s", day, direction, status)
        return
    if status != "SUCCESS":
        raise RuntimeError(f"{day} | {direction} : extraction en cours ou état inconnu")
    stored = collection.count_documents(key)
    if stored != state.get("stored_records"):
        raise RuntimeError(f"{day} | {direction} : incohérence entre logs et MongoDB")
    logger.info("SKIP | %s | %s | %s documents", day, direction, stored)


def _load_direction(extractor, collection, key, tracker, run_id):
    day, direction = key["target_date_str"], key["direction"]
    flights = extractor.fetch_day(day=day, direction=direction)
    if not flights:
        raise ValueError(f"{day} | {direction} : réponse vide")
    documents = [
        {**key, "flight_id": flight["id"], "raw_data": flight}
        for flight in flights
    ]
    stats = bulk_upsert(
        collection_name=COLLECTION, documents=documents, unique_fields=UNIQUE_FIELDS
    )
    stored = collection.count_documents(key)
    tracker.success(
        run_id=run_id, extracted=len(documents), inserted=stats["inserted"],
        modified=stats["modified"], stored=stored,
    )
    logger.info("SUCCESS | %s | %s | %s documents", day, direction, stored)


def ingest_day(
    day: str,
    extractor: AirFranceKLM,
    tracker: IngestionTracker,
    force: bool = False,
    *,
    directions=DIRECTIONS,
):
    """Traite les directions planifiées, ou les deux pour une ingestion quotidienne."""
    if not directions or any(item not in DIRECTIONS for item in directions):
        raise ValueError("Direction invalide")
    collection = get_mongo_db()[COLLECTION]
    logger.info("Date cible : %s", day)
    for direction in directions:
        key = {
            "source": "airfrance_klm", "airport": AIRPORT_IATA,
            "direction": direction, "target_date_str": day,
        }
        run_id = tracker.start(
            source=key["source"], airport=AIRPORT_IATA, direction=direction,
            day=day, force=force,
        )
        if run_id is None:
            _check_existing(tracker, collection, key)
            continue
        try:
            _load_direction(extractor, collection, key, tracker, run_id)
        except Exception as error:
            try:
                tracker.fail(run_id=run_id, error=error)
            except Exception:
                logger.exception("Impossible de journaliser l'échec")
                if isinstance(error, (NoDataError, OutOfRangeError)):
                    raise
            if isinstance(error, (NoDataError, OutOfRangeError)):
                logger.warning("Données indisponibles | %s | %s | %s", day, direction, error)
                continue
            if isinstance(error, QuotaExceeded):
                logger.warning("QUOTA_EXCEEDED | %s | %s | %s", day, direction, error)
            else:
                logger.error("FAILED | %s | %s | %s", day, direction, type(error).__name__)
            raise


def parse_args():
    parser = argparse.ArgumentParser(
        description="Pipeline Bronze DST Airlines"
    )

    group = parser.add_mutually_exclusive_group(
        required=True
    )

    group.add_argument(
        "--date",
        type=date.fromisoformat,
        help="Date unique YYYY-MM-DD"
    )

    group.add_argument(
        "--start-date",
        type=date.fromisoformat,
        help="Date de début YYYY-MM-DD"
    )

    parser.add_argument(
        "--end-date",
        type=date.fromisoformat,
        help="Date de fin YYYY-MM-DD"
    )

    parser.add_argument(
        "--force",
        action="store_true",
        help="Forcer une nouvelle extraction"
    )

    args = parser.parse_args()

    # Validation des arguments
    if bool(args.start_date) != bool(args.end_date):
        parser.error(
            "--start-date et --end-date sont obligatoires ensemble"
        )

    current_day = args.date or args.start_date
    end_day = args.date or args.end_date

    if current_day > end_day:
        parser.error(
            "La date de début dépasse la date de fin"
        )

    return current_day, end_day, args.force


def main():
    current_day, end_day, force = parse_args()
    logger.info("===== DÉBUT PIPELINE BRONZE =====")
    logger.info("Début : %s", current_day)
    logger.info("Fin : %s", end_day)
    logger.info("Force : %s", force)

    # Initialisation unique pour toute la période
    create_unique_index(
        COLLECTION,
        UNIQUE_FIELDS
    )

    tracker = IngestionTracker()
    extractor = AirFranceKLM()

    # Traitement journalier
    while current_day <= end_day:

        ingest_day(
            day=current_day.isoformat(),
            extractor=extractor,
            tracker=tracker,
            force=force
        )

        current_day += timedelta(days=1)

    logger.info("===== FIN PIPELINE BRONZE =====")


if __name__ == "__main__":

    try:
        main()

    except QuotaExceeded as error:

        logger.warning(
            "Pipeline suspendu : %s",
            error
        )

        raise SystemExit(75)