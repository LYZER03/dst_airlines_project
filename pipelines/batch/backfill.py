"""Backfill historique des données Air France-KLM."""

import argparse

from datetime import date, datetime, timedelta, timezone

from pipelines.batch.ingestion_bronze import (
    COLLECTION,
    UNIQUE_FIELDS,
    ingest_day
)

from pipelines.batch.ingestion_tracker import (
    IngestionTracker,
    LOCK_TIMEOUT_MINUTES
)

from pipelines.batch.extractors.airfrance_klm import AirFranceKLM
from pipelines.batch.loaders.mongo_loader import create_unique_index

from shared.afklm_http import get_quota
from shared.config import AFKLM_BACKFILL_DAYS, AIRPORT_IATA
from shared.database import get_mongo_db
from shared.logger import get_logger
from shared.quota_manager import QuotaExceeded


logger = get_logger("backfill")

FINAL_STATUS = {
    "SUCCESS",
    "NO_DATA",
    "OUT_OF_RANGE"
}


def plan(db, start: date, end: date, limit: int):
    """Sélectionne les journées historiques à traiter."""

    now = datetime.now(timezone.utc)

    cutoff = now - timedelta(
        minutes=LOCK_TIMEOUT_MINUTES
    )

    query = {
        "source": "airfrance_klm",
        "airport": AIRPORT_IATA,
        "target_date_str": {
            "$gte": start.isoformat(),
            "$lte": end.isoformat()
        }
    }

    # Chargement des états existants
    logs = {
        (doc["target_date_str"], doc["direction"]): doc
        for doc in db.ingestion_logs.find(query)
    }

    result = []
    day = start

    while day <= end and len(result) < limit:

        key = day.isoformat()

        pending = []

        for direction in ("arrival", "departure"):

            row = logs.get((key, direction), {})

            status = row.get("status")

            # Protection contre une ingestion concurrente
            if status == "RUNNING":

                started = row["started_at"].replace(
                    tzinfo=timezone.utc
                )

                if started >= cutoff:
                    raise RuntimeError(
                        f"Extraction en cours : "
                        f"{key} | {direction}"
                    )

            # Identification des directions manquantes
            if status not in FINAL_STATUS:
                pending.append(direction)

        if pending:
            result.append((key, pending))

        day += timedelta(days=1)

    return result


def main():

    parser = argparse.ArgumentParser(
        description="Backfill historique Air France-KLM"
    )

    parser.add_argument(
        "--start-date",
        type=date.fromisoformat,
        required=True
    )

    parser.add_argument(
        "--end-date",
        type=date.fromisoformat,
        required=True
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=min(10, AFKLM_BACKFILL_DAYS)
    )

    parser.add_argument(
        "--execute",
        action="store_true",
        help="Exécuter réellement les extractions"
    )

    args = parser.parse_args()

    # Validation des paramètres

    if not 1 <= args.limit <= min(10, AFKLM_BACKFILL_DAYS):
        parser.error("Limite de journées invalide")

    if not (
        args.start_date
        <= args.end_date
        < datetime.now(timezone.utc).date()
    ):
        parser.error(
            "Choisir une période passée et ordonnée en UTC"
        )

    db = get_mongo_db()

    logger.info("===== PLANIFICATION BACKFILL =====")

    jobs = plan(
        db,
        args.start_date,
        args.end_date,
        args.limit
    )

    estimated_calls = 0

    for day, directions in jobs:

        estimated_calls += 4 * len(directions)

        logger.info(
            "%s | %s",
            day,
            ", ".join(directions)
        )

    logger.info(
        "Journées sélectionnées : %s",
        len(jobs)
    )

    logger.info(
        "Appels API estimés : %s",
        estimated_calls
    )

    if not jobs:
        logger.info("Aucune journée à traiter")
        return

    # Mode simulation par défaut
    if not args.execute:
        logger.info("MODE SIMULATION - Aucun appel API")
        return

    # Initialisation des composants

    quota = get_quota()

    # Plafond de 80 appels cumulés pour le backfill
    # afin de conserver une réserve sur le budget de 88.
    quota.budget = min(quota.budget, 80)

    tracker = IngestionTracker()
    extractor = AirFranceKLM()

    create_unique_index(
        COLLECTION,
        UNIQUE_FIELDS
    )

    logger.info("===== DÉBUT BACKFILL =====")

    for day, directions in jobs:

        usage = quota.get_usage()

        estimated_day_calls = 4 * len(directions)

        if usage["remaining"] < estimated_day_calls:

            logger.warning(
                "Budget estimé insuffisant pour %s | "
                "Disponible : %s | Estimation : %s",
                day,
                usage["remaining"],
                estimated_day_calls
            )

            return 75

        logger.info(
            "Traitement du %s | Budget restant : %s",
            day,
            usage["remaining"]
        )

        ingest_day(
            day=day,
            extractor=extractor,
            tracker=tracker
        )

    logger.info("===== FIN BACKFILL =====")

    logger.info(
        "Consommation API : %s",
        quota.get_usage()
    )


if __name__ == "__main__":

    try:
        raise SystemExit(main())

    except QuotaExceeded as error:

        logger.warning(
            "Backfill suspendu : %s",
            error
        )

        raise SystemExit(75)