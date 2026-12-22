"""Pipeline d'ingestion Bronze de DST Airlines."""

import argparse

from datetime import date

from pipelines.batch.extractors.airfrance_klm import AirFranceKLM

from pipelines.batch.loaders.mongo_loader import (
    create_unique_index,
    bulk_upsert
)

from shared.config import AIRPORT_IATA
from shared.database import get_mongo_db
from shared.logger import get_logger


logger = get_logger(__name__)


COLLECTION = "bronze_schedules"

UNIQUE_FIELDS = [
    "source",
    "airport",
    "direction",
    "target_date_str",
    "flight_id"
]


def ingest_airfrance_klm(day: str):
    """Ingestion des départs et arrivées Air France."""

    logger.info("===== INGESTION BRONZE AF-KLM =====")
    logger.info("Date cible : %s", day)

    extractor = AirFranceKLM()

    create_unique_index(
        COLLECTION,
        UNIQUE_FIELDS
    )

    total_extracted = 0
    total_inserted = 0
    total_modified = 0

    for direction in ["arrival", "departure"]:

        logger.info("Extraction : %s", direction)

        flights = extractor.fetch_day(
            day=day,
            direction=direction
        )

        documents = [
            {
                "source": "airfrance_klm",
                "airport": AIRPORT_IATA,
                "direction": direction,
                "target_date_str": day,
                "flight_id": flight["id"],
                "raw_data": flight
            }
            for flight in flights
        ]

        stats = bulk_upsert(
            collection_name=COLLECTION,
            documents=documents,
            unique_fields=UNIQUE_FIELDS
        )

        total_extracted += len(documents)
        total_inserted += stats["inserted"]
        total_modified += stats["modified"]

    db = get_mongo_db()

    total_stored = db[COLLECTION].count_documents({
        "source": "airfrance_klm",
        "airport": AIRPORT_IATA,
        "target_date_str": day
    })

    logger.info("===== BILAN INGESTION =====")

    logger.info("Documents extraits : %s", total_extracted)
    logger.info("Documents insérés : %s", total_inserted)
    logger.info("Documents modifiés : %s", total_modified)
    logger.info("Documents en base : %s", total_stored)

    if total_stored != total_extracted:
        raise ValueError(
            "Incohérence entre extraction et stockage MongoDB"
        )

    logger.info("Ingestion Bronze terminée avec succès")


def main():

    parser = argparse.ArgumentParser(
        description="Ingestion Bronze DST Airlines"
    )

    parser.add_argument(
        "--date",
        required=True,
        help="Date cible au format YYYY-MM-DD"
    )

    args = parser.parse_args()

    day = date.fromisoformat(args.date).isoformat()

    ingest_airfrance_klm(day)


if __name__ == "__main__":
    main()