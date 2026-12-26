"""Test du gestionnaire de quotas sans appel API."""

from uuid import uuid4

from shared.database import get_mongo_db
from shared.logger import get_logger

from shared.quota_manager import (
    QuotaManager,
    QuotaExceeded
)


logger = get_logger("test_quota_manager")


def main():

    db = get_mongo_db()

    collection = db["api_usage"]

    source = f"test_api_{uuid4().hex}"

    try:

        quota = QuotaManager(
            collection=collection,
            source=source,
            budget=3,
            limit=3,
            interval=1
        )

        logger.info("TEST 1 - Première réservation")

        remaining = quota.reserve()

        assert remaining == 2

        logger.info("TEST 2 - Deuxième réservation")

        remaining = quota.reserve()

        assert remaining == 1

        logger.info("TEST 3 - Troisième réservation")

        remaining = quota.reserve()

        assert remaining == 0

        logger.info("TEST 4 - Dépassement du quota")

        try:

            quota.reserve()

        except QuotaExceeded as error:

            logger.info("Blocage attendu : %s", error)

        else:

            raise AssertionError(
                "Le quota aurait dû être bloqué"
            )

        logger.info("TEST 5 - Persistance du quota")

        new_quota = QuotaManager(
            collection=collection,
            source=source,
            budget=3,
            limit=3,
            interval=1
        )

        usage = new_quota.get_usage()

        logger.info("Consommation : %s", usage)

        assert usage["used"] == 3
        assert usage["remaining"] == 0

        logger.info("TEST 6 - Expiration des appels")

        collection.update_one(
            {"_id": source},
            {
                "$set": {
                    "calls": [0, 0, 0]
                }
            }
        )

        usage = new_quota.get_usage()

        assert usage["used"] == 0
        assert usage["remaining"] == 3

        logger.info("Tous les tests sont validés")

    finally:

        collection.delete_one({
            "_id": source
        })

        logger.info("Nettoyage des données de test")


if __name__ == "__main__":
    main()