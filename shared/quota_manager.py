"""Gestion persistante des quotas API sur 24 heures."""

import time

from datetime import datetime, timezone

from shared.logger import get_logger


logger = get_logger(__name__)


class QuotaExceeded(RuntimeError):
    """Exception déclenchée lorsque le budget est épuisé."""

    pass


class QuotaManager:
    """Gestion des quotas et de la fréquence des appels API."""

    def __init__(
        self,
        collection,
        source: str,
        budget: int,
        limit: int,
        interval: float = 2
    ):

        if not 0 < budget <= limit or interval < 0:
            raise ValueError("Configuration du quota invalide")

        self.col = collection
        self.source = source
        self.budget = budget
        self.interval = interval

        # Initialisation du compteur
        self.col.update_one(
            {"_id": source},
            {
                "$setOnInsert": {
                    "version": 0,
                    "calls": []
                }
            },
            upsert=True
        )

    def reserve(self) -> int:
        """Réserve un appel API avant son exécution."""

        while True:

            doc = self.col.find_one({
                "_id": self.source
            })

            now = datetime.now(timezone.utc).timestamp()

            # Conservation des appels des 24 dernières heures
            calls = [
                timestamp
                for timestamp in doc["calls"]
                if timestamp > now - 86400
            ]

            # Vérification du budget
            if len(calls) >= self.budget:

                release = sorted(calls)[-self.budget] + 86400

                retry = datetime.fromtimestamp(
                    release,
                    timezone.utc
                )

                raise QuotaExceeded(
                    f"Budget atteint pour {self.source}. "
                    f"Réessayer après {retry}"
                )

            # Respect du délai entre deux appels
            wait = max(calls, default=0) + self.interval - now

            if wait > 0:
                time.sleep(wait)
                continue

            # Réservation atomique du quota
            result = self.col.update_one(
                {
                    "_id": self.source,
                    "version": doc["version"]
                },
                {
                    "$set": {
                        "calls": calls + [now]
                    },
                    "$inc": {
                        "version": 1
                    }
                }
            )

            if result.modified_count == 1:

                remaining = self.budget - len(calls) - 1

                logger.info(
                    "API %s | Budget restant : %s/%s",
                    self.source,
                    remaining,
                    self.budget
                )

                return remaining

    def get_usage(self) -> dict:
        """Retourne la consommation actuelle."""

        doc = self.col.find_one({
            "_id": self.source
        })

        now = datetime.now(timezone.utc).timestamp()

        calls = [
            timestamp
            for timestamp in doc["calls"]
            if timestamp > now - 86400
        ]

        return {
            "source": self.source,
            "budget": self.budget,
            "used": len(calls),
            "remaining": max(0, self.budget - len(calls))
        }