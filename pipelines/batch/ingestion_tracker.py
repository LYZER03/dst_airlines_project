"""Suivi des exécutions des pipelines d'ingestion Bronze."""

from datetime import datetime, timezone, timedelta
from uuid import uuid4

from pymongo.errors import DuplicateKeyError

from shared.database import get_mongo_db
from shared.logger import get_logger
from shared.quota_manager import QuotaExceeded
from shared.exceptions import NoDataError, OutOfRangeError

logger = get_logger(__name__)

COLLECTION = "ingestion_logs"

LOCK_TIMEOUT_MINUTES = 30


class IngestionTracker:
    """Gestion des statuts et des reprises d'ingestion."""

    def __init__(self):

        self.db = get_mongo_db()
        self.collection = self.db[COLLECTION]

        self.collection.create_index(
            [
                ("source", 1),
                ("airport", 1),
                ("direction", 1),
                ("target_date_str", 1)
            ],
            unique=True,
            name="unique_ingestion"
        )

    def start(
        self,
        source: str,
        airport: str,
        direction: str,
        day: str,
        force: bool = False
    ) -> str | None:
        """Réserve une extraction si elle doit être exécutée."""

        now = datetime.now(timezone.utc)

        expiration = now - timedelta(
            minutes=LOCK_TIMEOUT_MINUTES
        )

        run_id = str(uuid4())

        key = {
            "source": source,
            "airport": airport,
            "direction": direction,
            "target_date_str": day
        }

        statuses = [
            "FAILED",
            "PENDING",
            "QUOTA_EXCEEDED"
        ]

        if force:
            statuses.extend([
                "SUCCESS",
                "NO_DATA",
                "OUT_OF_RANGE"
            ])

        query = {
            **key,
            "$or": [
                {"status": {"$in": statuses}},
                {
                    "status": "RUNNING",
                    "started_at": {"$lt": expiration}
                }
            ]
        }

        try:

            self.collection.update_one(
                query,
                {
                    "$set": {
                        **key,
                        "run_id": run_id,
                        "status": "RUNNING",
                        "started_at": now,
                        "finished_at": None,
                        "error_message": None,
                        "duration_seconds": None,
                        "extracted_records": 0,
                        "inserted_records": 0,
                        "modified_records": 0,
                        "stored_records": 0
                    },
                    "$inc": {
                        "attempts": 1
                    }
                },
                upsert=True
            )

        except DuplicateKeyError:

            existing = self.collection.find_one(key)

            logger.info(
                "Extraction ignorée | %s | %s | %s | %s",
                source,
                day,
                direction,
                existing.get("status") if existing else "UNKNOWN"
            )

            return None

        logger.info(
            "RUNNING | %s | %s | %s",
            source,
            day,
            direction
        )

        return run_id

    def success(
        self,
        run_id: str,
        extracted: int,
        inserted: int,
        modified: int,
        stored: int
    ):
        """Enregistre une extraction réussie."""

        if extracted != stored:
            raise ValueError(
                "Le nombre de documents stockés est incohérent"
            )

        self._finish(
            run_id,
            "SUCCESS",
            {
                "extracted_records": extracted,
                "inserted_records": inserted,
                "modified_records": modified,
                "stored_records": stored
            }
        )

    def fail(self, run_id: str, error: Exception):
        """Enregistre le statut selon la nature de l'erreur."""

        if isinstance(error, QuotaExceeded):
            status = "QUOTA_EXCEEDED"

        elif isinstance(error, NoDataError):
            status = "NO_DATA"

        elif isinstance(error, OutOfRangeError):
            status = "OUT_OF_RANGE"

        else:
            status = "FAILED"

        self._finish(
            run_id,
            status,
            {
                "error_message": type(error).__name__
            }
        )
        
    def _finish(
        self,
        run_id: str,
        status: str,
        values: dict
    ):
        """Finalise une exécution et calcule sa durée."""

        now = datetime.now(timezone.utc)

        query = {
            "run_id": run_id,
            "status": "RUNNING"
        }

        execution = self.collection.find_one(query)

        if not execution:
            raise RuntimeError(
                "Exécution introuvable ou verrou expiré"
            )

        started_at = execution["started_at"]

        if started_at.tzinfo is None:
            started_at = started_at.replace(
                tzinfo=timezone.utc
            )

        duration = (now - started_at).total_seconds()

        result = self.collection.update_one(
            query,
            {
                "$set": {
                    **values,
                    "status": status,
                    "finished_at": now,
                    "duration_seconds": round(duration, 2)
                }
            }
        )

        if result.matched_count != 1:
            raise RuntimeError(
                "Le verrou de cette exécution a été perdu"
            )

        logger.info(
            "%s | %s | %s | %.2f secondes",
            status,
            execution["target_date_str"],
            execution["direction"],
            duration
        )