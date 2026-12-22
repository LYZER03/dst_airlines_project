"""Vérification de la pagination Air France-KLM."""

import os
import time

import requests
from dotenv import load_dotenv

from shared.logger import get_logger

from shared.afklm_http import afklm_get

load_dotenv()

logger = get_logger("check_klm_pagination")

API_KEY = os.getenv("KLMAIRFRANCE_API_KEY")

BASE_URL = "https://api.airfranceklm.com/opendata/flightstatus"

HEADERS = {
    "API-Key": API_KEY,
    "Accept": "application/hal+json",
    "Accept-Language": "en-GB"
}


def main():

    if not API_KEY:
        raise ValueError("Clé API manquante")

    params = {
        "startRange": "2026-12-21T00:00:00Z",
        "endRange": "2026-12-21T23:59:59Z",
        "operatingAirlineCode": "AF",
        "destination": "CDG",
        "movementType": "A"
    }

    tests = [
        {},
        {"pageNumber": 1},
        {"page": 1}
    ]

    first_page_ids = set()

    for index, pagination in enumerate(tests):

        if index > 0:
            time.sleep(2)

        logger.info("=" * 50)
        logger.info("Paramètres pagination : %s", pagination)

        response = requests.afklm_get(
            BASE_URL,
            headers=HEADERS,
            params={**params, **pagination},
            timeout=30
        )

        logger.info("HTTP Status : %s", response.status_code)

        if response.status_code in (401, 403, 429):
            logger.warning("Arrêt des appels API")
            break

        if response.status_code != 200:
            logger.warning("Paramètre non validé")
            if index == 0:
                break
            continue

        data = response.json()

        flights = data.get("operationalFlights", [])
        page = data.get("page", {})

        logger.info("Pagination : %s", page)
        logger.info("Nombre de vols : %s", len(flights))

        logger.info(
            "Liens disponibles : %s",
            list(data.get("_links", {}).keys())
        )

        logger.info(
            "Lien HTTP suivant disponible : %s",
            "next" in response.links
        )

        ids = {
            flight["id"]
            for flight in flights
            if flight.get("id")
        }

        if flights:
            logger.info(
                "Premier vol : %s",
                flights[0].get("id")
            )

            logger.info(
                "Dernier vol : %s",
                flights[-1].get("id")
            )

        if index == 0:
            first_page_ids = ids
            continue

        duplicates = first_page_ids.intersection(ids)

        logger.info(
            "Vols communs avec la première page : %s",
            len(duplicates)
        )

        if (
            page.get("pageNumber") == 1
            and ids
            and first_page_ids
            and not duplicates
        ):
            logger.info(
                "Pagination validée avec : %s",
                pagination
            )
            break

        logger.warning("Pagination non confirmée")


if __name__ == "__main__":
    main()