"""Diagnostic des données Air France-KLM pour CDG."""

import os
import json
import time

from datetime import datetime, timezone, timedelta

import requests
from dotenv import load_dotenv

from shared.logger import get_logger

from shared.afklm_http import afklm_get

load_dotenv()

logger = get_logger("check_airfrance_klm")

API_KEY = os.getenv("KLMAIRFRANCE_API_KEY")

BASE_URL = "https://api.airfranceklm.com/opendata/flightstatus"

HEADERS = {
    "API-Key": API_KEY,
    "Accept": "application/hal+json",
    "Accept-Language": "en-GB"
}


def check_flights(date: str, direction: str):

    params = {
        "startRange": f"{date}T00:00:00Z",
        "endRange": f"{date}T23:59:59Z",
        "operatingAirlineCode": "AF"
    }

    if direction == "arrival":
        params["destination"] = "CDG"
        params["movementType"] = "A"

    elif direction == "departure":
        params["origin"] = "CDG"
        params["movementType"] = "D"

    else:
        raise ValueError("Direction invalide")

    logger.info("=" * 60)
    logger.info("Date : %s", date)
    logger.info("Direction : %s", direction)

    try:
        response = requests.afklm_get(
            BASE_URL,
            headers=HEADERS,
            params=params,
            timeout=30
        )

        logger.info("HTTP Status : %s", response.status_code)

        if response.status_code != 200:

            message = response.text.replace(API_KEY, "***")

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

        legs = flight.get("flightLegs") or []

        #if legs:
        #    logger.info("Structure complète du premier segment :")
        #
        #    print(
        #        json.dumps(
        #            legs[0],
        #            indent=4,
        #            ensure_ascii=False
        #        )
        #    )

        return response.status_code

    except requests.RequestException as error:
        logger.error("Erreur réseau : %s", type(error).__name__)
        return None

    except ValueError:
        logger.error("Réponse JSON invalide")
        return None


def main():

    if not API_KEY:
        raise ValueError("Clé API absente du .env")

    yesterday = (
        datetime.now(timezone.utc) - timedelta(days=1)
    ).strftime("%Y-%m-%d")

    tests = [
        ("2026-12-21", "arrival"),
        ("2026-12-21", "departure"),
        ("2026-06-26", "arrival"),
        ("2026-06-26", "departure")
    ]

    for index, (date, direction) in enumerate(tests):

        if index > 0:
            time.sleep(2)

        status = check_flights(date, direction)

        if status in (401, 403, 429):
            logger.warning("Arrêt des appels API")
            break
            

if __name__ == "__main__":
    main()