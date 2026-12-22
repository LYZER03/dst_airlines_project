"""Test d'intégration de l'extracteur Air France-KLM."""

from pipelines.batch.extractors.airfrance_klm import AirFranceKLM
from shared.logger import get_logger


logger = get_logger("test_klm_extractor")


def main():

    extractor = AirFranceKLM()

    day = "2026-12-21"

    arrivals = extractor.fetch_day(
        day=day,
        direction="arrival"
    )

    departures = extractor.fetch_day(
        day=day,
        direction="departure"
    )

    logger.info("=" * 50)
    logger.info("RÉSULTAT FINAL")
    logger.info("=" * 50)

    logger.info("Arrivées : %s", len(arrivals))
    logger.info("Départs : %s", len(departures))

    logger.info(
        "Total des résultats : %s",
        len(arrivals) + len(departures)
    )

    arrival_ids = {flight["id"] for flight in arrivals}
    departure_ids = {flight["id"] for flight in departures}

    logger.info(
        "Identifiants communs aux deux directions : %s",
        len(arrival_ids & departure_ids)
    )


if __name__ == "__main__":
    main()