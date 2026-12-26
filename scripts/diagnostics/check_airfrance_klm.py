"""Diagnostic des données Air France-KLM pour CDG."""

import requests

from pipelines.batch.extractors.airfrance_klm import AirFranceKLM, flight_params
from shared.afklm_http import afklm_get, QuotaExceeded
from shared.config import AFKLM_BASE_URL, API_TIMEOUT
from shared.logger import get_logger

logger = get_logger(__name__)


def check_flights(date: str, direction: str):

    params = flight_params(date, direction)
    headers = AirFranceKLM().headers

    logger.info("=" * 60)
    logger.info("Date : %s", date)
    logger.info("Direction : %s", direction)

    try:
        response = afklm_get(
            AFKLM_BASE_URL,
            headers=headers,
            params=params,
            timeout=API_TIMEOUT
        )

        logger.info("HTTP Status : %s", response.status_code)

        if response.status_code != 200:

            message = response.text.replace(headers["API-Key"], "***")

            logger.warning(
                "Erreur API : %s",
                message[:500]
            )

            return response.status_code

        data = response.json()

        flights = data.get("operationalFlights", [])
        page = data.get("page", {})

        logger.info("Nombre de vols : %s", len(flights))
        logger.info("Pagination : %s", page)

        if not flights:
            logger.warning("Aucun vol trouvé")
            return 200

        flight = flights[0]

        logger.info("Flight ID : %s", flight.get("id"))
        logger.info("Vol : %s", flight.get("flightNumber"))
        logger.info("Route : %s", flight.get("route"))
        logger.info("Compagnie : %s", flight.get("airline"))
        logger.info("Statut : %s", flight.get("flightStatusPublic"))

        return response.status_code

    except requests.RequestException as error:
        logger.error("Erreur réseau : %s", type(error).__name__)
        return None

    except ValueError:
        logger.error("Réponse JSON invalide")
        return None


def main():

    tests = [
        ("2026-12-21", "arrival"),
        ("2026-12-21", "departure"),
        ("2026-06-26", "arrival"),
        ("2026-06-26", "departure")
    ]

    for date, direction in tests:

        status = check_flights(date, direction)

        if status in (401, 403):
            logger.warning("Arrêt des appels API")
            break


if __name__ == "__main__":
    try:
        main()
    except QuotaExceeded as error:
        logger.warning("Diagnostic suspendu : %s", error)
        raise SystemExit(75)
