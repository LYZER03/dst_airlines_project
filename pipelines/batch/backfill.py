"""Backfill historique des données Air France-KLM."""

import argparse
import time

from datetime import date, datetime, timedelta, timezone

from pipelines.batch.ingestion_bronze import (
    COLLECTION,
    DIRECTIONS,
    UNIQUE_FIELDS,
    ingest_day
)

from pipelines.batch.bronze.ingestion_tracker import (
    IngestionTracker,
    LOCK_TIMEOUT_MINUTES
)

from pipelines.batch.bronze.airfrance_klm import AirFranceKLM
from pipelines.batch.bronze.mongo_loader import create_unique_index

from shared.afklm_http import get_quota
from shared.config import (
    AFKLM_BACKFILL_DAYS, AFKLM_BACKFILL_BUDGET,
    AFKLM_ESTIMATED_CALLS_PER_DIRECTION, AIRPORT_IATA,
)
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

        for direction in DIRECTIONS:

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


def parse_args():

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
        default=AFKLM_BACKFILL_DAYS
    )

    parser.add_argument(
        "--execute",
        action="store_true",
        help="Exécuter réellement les extractions"
    )

    args = parser.parse_args()

    # Validation des paramètres

    if not 1 <= args.limit <= AFKLM_BACKFILL_DAYS:
        parser.error("Limite de journées invalide")

    if not (
        args.start_date
        <= args.end_date
        < datetime.now(timezone.utc).date()
    ):
        parser.error(
            "Choisir une période passée et ordonnée en UTC"
        )

    return args


def estimate_calls(directions):
    return AFKLM_ESTIMATED_CALLS_PER_DIRECTION * len(directions)


# Temps cumulé de pause pour tout le lot, hors traitement des vols.
MAX_QUOTA_WAIT_SECONDS = 300
QUOTA_POLL_SECONDS = 5


def execute_jobs(jobs, quota):
    tracker = IngestionTracker()
    extractor = AirFranceKLM()
    create_unique_index(COLLECTION, UNIQUE_FIELDS)

    wait_left = MAX_QUOTA_WAIT_SECONDS
    for day, directions in jobs:
        required = estimate_calls(directions)
        remaining = quota.get_usage()["remaining"]
        if remaining < required and wait_left > 0:
            logger.info(
                "Attente quota pour %s | Disponible : %s | Estimation : %s | Max : %s s",
                day, remaining, required, wait_left,
            )
            while remaining < required and wait_left > 0:
                pause = min(QUOTA_POLL_SECONDS, wait_left)
                time.sleep(pause)
                wait_left -= pause
                remaining = quota.get_usage()["remaining"]
        if remaining < required:
            logger.warning(
                "Budget estimé insuffisant pour %s | Disponible : %s | Estimation : %s",
                day, remaining, required,
            )
            return 75
        logger.info("Traitement du %s | Budget restant : %s", day, remaining)
        ingest_day(day=day, extractor=extractor, tracker=tracker, directions=directions)
    logger.info("Consommation API : %s", quota.get_usage())
    return 0


def main():
    args = parse_args()
    jobs = plan(get_mongo_db(), args.start_date, args.end_date, args.limit)
    for day, directions in jobs:
        logger.info("%s | %s", day, ", ".join(directions))
    logger.info("Journées sélectionnées : %s", len(jobs))
    logger.info("Appels API estimés : %s", sum(estimate_calls(d) for _, d in jobs))
    if not jobs:
        logger.info("Aucune journée à traiter")
        return 0
    if not args.execute:
        logger.info("MODE SIMULATION - Aucun appel API")
        return 0

    # Le client HTTP partage cette instance. Rétablir le budget même en cas d'erreur.
    quota = get_quota()
    previous_budget = quota.budget
    try:
        quota.budget = min(previous_budget, AFKLM_BACKFILL_BUDGET)
        return execute_jobs(jobs, quota)
    finally:
        quota.budget = previous_budget


if __name__ == "__main__":

    try:
        raise SystemExit(main())

    except QuotaExceeded as error:

        logger.warning(
            "Backfill suspendu : %s",
            error
        )

        raise SystemExit(75)