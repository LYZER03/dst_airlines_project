"""Test du suivi des exécutions Bronze."""

from uuid import uuid4

from pipelines.batch.bronze.ingestion_tracker import IngestionTracker
from shared.logger import get_logger


logger = get_logger("test_ingestion_tracker")


def main():

    tracker = IngestionTracker()

    source = f"test_{uuid4().hex}"

    params = {
        "source": source,
        "airport": "CDG",
        "direction": "arrival",
        "day": "2026-12-21"
    }

    try:

        logger.info("TEST 1 - Première exécution")

        run_id = tracker.start(**params)

        assert run_id is not None

        logger.info("TEST 2 - Exécution concurrente")

        concurrent_run = tracker.start(**params)

        assert concurrent_run is None

        logger.info("TEST 3 - Simulation de succès")

        tracker.success(
            run_id=run_id,
            extracted=344,
            inserted=344,
            modified=0,
            stored=344
        )

        logger.info("TEST 4 - Journée déjà traitée")

        skipped_run = tracker.start(**params)

        assert skipped_run is None

        logger.info("TEST 5 - Actualisation forcée")

        forced_run = tracker.start(
            **params,
            force=True
        )

        assert forced_run is not None

        logger.info("TEST 6 - Simulation d'erreur API")

        tracker.fail(
            forced_run,
            RuntimeError("Erreur API simulée")
        )

        logger.info("TEST 7 - Reprise après erreur")

        retry_run = tracker.start(**params)

        assert retry_run is not None

        tracker.success(
            run_id=retry_run,
            extracted=344,
            inserted=0,
            modified=0,
            stored=344
        )

        result = tracker.collection.find_one({
            "source": source
        })

        assert result["status"] == "SUCCESS"
        assert result["attempts"] == 3

        logger.info("Tous les tests sont validés")

    finally:

        tracker.collection.delete_one({
            "source": source
        })

        logger.info("Nettoyage des données de test")


if __name__ == "__main__":
    main()