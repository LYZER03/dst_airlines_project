"""Pipeline Bronze avec suivi des exécutions et backfill."""

import argparse

from datetime import date, timedelta

from pipelines.batch.extractors.airfrance_klm import AirFranceKLM
from pipelines.batch.ingestion_tracker import IngestionTracker

from pipelines.batch.loaders.mongo_loader import (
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


def ingest_day(
    day: str,
    extractor: AirFranceKLM,
    tracker: IngestionTracker,
    force: bool = False
):
    """Traite les arrivées et les départs d'une journée."""

    collection = get_mongo_db()[COLLECTION]

    logger.info("=" * 60)
    logger.info("Date cible : %s", day)

    for direction in ("arrival", "departure"):

        key = {
            "source": "airfrance_klm",
            "airport": AIRPORT_IATA,
            "direction": direction,
            "target_date_str": day
        }

        # Vérification du statut de l'ingestion
        run_id = tracker.start(
            source="airfrance_klm",
            airport=AIRPORT_IATA,
            direction=direction,
            day=day,
            force=force
        )

        if run_id is None:

            state = tracker.collection.find_one(key) or {}

            if state.get("status") in ("NO_DATA", "OUT_OF_RANGE"):

                logger.warning(
                    "SKIP | %s | %s | %s",
                    day,
                    direction,
                    state.get("status")
                )

                continue

            if state.get("status") != "SUCCESS":
                raise RuntimeError(
                    f"{day} | {direction} : "
                    "extraction en cours ou état inconnu"
                )

            stored = collection.count_documents(key)

            if stored != state.get("stored_records"):
                raise RuntimeError(
                    f"{day} | {direction} : "
                    "incohérence entre logs et MongoDB"
                )

            logger.info(
                "SKIP | %s | %s | %s documents",
                day,
                direction,
                stored
            )

            continue

        try:

            # 1. Extraction API
            flights = extractor.fetch_day(
                day=day,
                direction=direction
            )

            if not flights:
                raise ValueError(
                    f"{day} | {direction} : réponse vide"
                )

            # 2. Construction des documents Bronze
            documents = [
                {
                    **key,
                    "flight_id": flight["id"],
                    "raw_data": flight
                }
                for flight in flights
            ]

            # 3. Chargement MongoDB
            stats = bulk_upsert(
                collection_name=COLLECTION,
                documents=documents,
                unique_fields=UNIQUE_FIELDS
            )

            # 4. Contrôle de complétude
            stored = collection.count_documents(key)

            # 5. Enregistrement du succès
            tracker.success(
                run_id=run_id,
                extracted=len(documents),
                inserted=stats["inserted"],
                modified=stats["modified"],
                stored=stored
            )

            logger.info(
                "SUCCESS | %s | %s | %s documents",
                day,
                direction,
                stored
            )
            
        except (NoDataError, OutOfRangeError) as error:

            tracker.fail(
                run_id=run_id,
                error=error
            )

            logger.warning(
                "Données indisponibles | %s | %s | %s",
                day,
                direction,
                error
            )

            continue

        except QuotaExceeded as error:

            tracker.fail(
                run_id=run_id,
                error=error
            )

            logger.warning(
                "QUOTA_EXCEEDED | %s | %s | %s",
                day,
                direction,
                error
            )

            raise    

        except Exception as error:

            try:
                tracker.fail(
                    run_id=run_id,
                    error=error
                )

            except Exception:
                logger.exception(
                    "Impossible de journaliser l'échec"
                )

            logger.error(
                "FAILED | %s | %s | %s",
                day,
                direction,
                type(error).__name__
            )

            raise


def main():
    """Point d'entrée du pipeline Bronze."""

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

    logger.info("===== DÉBUT PIPELINE BRONZE =====")
    logger.info("Début : %s", current_day)
    logger.info("Fin : %s", end_day)
    logger.info("Force : %s", args.force)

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
            force=args.force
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