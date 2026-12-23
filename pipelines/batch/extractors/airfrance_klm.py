"""Extracteur des vols Air France-KLM."""

import time
from datetime import date

import requests

from shared.config import (
    KLM_API_KEY,
    AFKLM_BASE_URL,
    API_TIMEOUT,
    API_MAX_RETRIES,
    AIRPORT_IATA,
    AIRLINE_IATA,
)

from shared.logger import get_logger
from shared.afklm_http import afklm_get
from shared.exceptions import NoDataError, OutOfRangeError

logger = get_logger(__name__)


def flight_params(day: str, direction: str) -> dict:
    """Filtres communs aux diagnostics et à l’ingestion."""
    day = date.fromisoformat(day).isoformat()

    filters = {
        "arrival": {
            "destination": AIRPORT_IATA,
            "movementType": "A"
        },
        "departure": {
            "origin": AIRPORT_IATA,
            "movementType": "D"
        }
    }

    if direction not in filters:
        raise ValueError("Direction invalide")

    return {
        "startRange": f"{day}T00:00:00Z",
        "endRange": f"{day}T23:59:59Z",
        "operatingAirlineCode": AIRLINE_IATA,
        **filters[direction]
    }


class AirFranceKLM:
    """Extraction des vols avec pagination et limitation du débit."""

    def __init__(self):

        if not KLM_API_KEY:
            raise ValueError("Clé API Air France-KLM absente")

        self.headers = {
            "API-Key": KLM_API_KEY,
            "Accept": "application/hal+json",
            "Accept-Language": "en-GB"
        }



    def _get(self, params: dict) -> dict:
        """Exécute une requête avec gestion des quotas et retries."""

        for attempt in range(API_MAX_RETRIES + 1):

            try:

                response = afklm_get(
                    AFKLM_BASE_URL,
                    headers=self.headers,
                    params=params,
                    timeout=API_TIMEOUT
                )

            except (
                requests.Timeout,
                requests.ConnectionError
            ) as error:

                if attempt == API_MAX_RETRIES:
                    raise

                logger.warning(
                    "Erreur réseau : %s",
                    type(error).__name__
                )

            else:

                if response.status_code == 200:
                    return response.json()

                if response.status_code in (404, 416):

                    try:
                        payload = response.json()

                        errors = payload.get("errors", [])

                        error_names = {
                            error.get("name")
                            for error in errors
                            if isinstance(error, dict)
                        }

                    except (ValueError, AttributeError, TypeError):
                        error_names = set()

                    if (
                        response.status_code == 404
                        and "FLIGHT NOT FOUND" in error_names
                        and params.get("pageNumber", 0) == 0
                    ):
                        raise NoDataError(
                            "Aucun vol disponible pour cette requête"
                        )

                    if (
                        response.status_code == 416
                        and "INVALID RANGE" in error_names
                    ):
                        raise OutOfRangeError(
                            "Date hors de la période accessible"
                        )

                retryable = (500, 502, 503, 504)

                if (
                    response.status_code not in retryable
                    or attempt == API_MAX_RETRIES
                ):

                    try:
                        payload = response.json()

                        errors = payload.get("errors", [])

                        descriptions = [
                            str(error.get("description", ""))
                            for error in errors
                            if isinstance(error, dict)
                        ]

                        message = " | ".join(descriptions)

                    except (ValueError, AttributeError, TypeError):
                        message = "Réponse API non exploitable"

                    if not message:
                        message = "Aucune description disponible"

                    message = message.replace(KLM_API_KEY, "***")

                    logger.error(
                        "API AF-KLM | HTTP %s | %s",
                        response.status_code,
                        message[:500]
                    )

                    raise RuntimeError(
                        f"HTTP {response.status_code} | {message[:500]}"
                    )

            delay = 2 ** (attempt + 1)

            logger.warning(
                "Nouvelle tentative dans %s secondes",
                delay
            )

            time.sleep(delay)

        raise RuntimeError("Échec des appels API")

    def fetch_day(self, day: str, direction: str) -> list:
        """Récupère tous les vols d'une journée UTC."""

        params = flight_params(day, direction)

        flights = {}
        page_number = 0

        logger.info(
            "Début extraction | %s | %s",
            day,
            direction
        )

        while True:

            data = self._get({
                **params,
                "pageNumber": page_number
            })

            page = data["page"]
            rows = data["operationalFlights"]

            if page_number == 0:
                total = page["fullCount"]
                total_pages = page["totalPages"]

            # Vérification de la pagination
            if (
                page["pageNumber"] != page_number
                or page["fullCount"] != total
                or page["totalPages"] != total_pages
                or page["pageCount"] != len(rows)
                or (total and (not rows or total_pages < 1))
            ):
                raise ValueError(
                    f"Pagination incohérente : page {page_number}"
                )

            # Vérification des identifiants
            for flight in rows:

                flight_id = flight.get("id")

                if not flight_id:
                    raise ValueError("Identifiant de vol absent")

                if flight_id in flights:
                    raise ValueError(
                        f"Vol dupliqué : {flight_id}"
                    )

                flights[flight_id] = flight

            logger.info(
                "%s | %s | Page %s/%s | %s/%s vols",
                day,
                direction,
                page_number + 1,
                total_pages,
                len(flights),
                total
            )

            page_number += 1

            if page_number >= total_pages:
                break

        # Contrôle de complétude
        if len(flights) != total:
            raise ValueError(
                f"Extraction incomplète : {len(flights)}/{total}"
            )

        logger.info(
            "Extraction terminée : %s vols",
            len(flights)
        )

        return list(flights.values())