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
        "arrival": {"destination": AIRPORT_IATA, "movementType": "A"},
        "departure": {"origin": AIRPORT_IATA, "movementType": "D"},
    }

    if direction not in filters:
        raise ValueError("Direction invalide")

    return {
        "startRange": f"{day}T00:00:00Z",
        "endRange": f"{day}T23:59:59Z",
        "operatingAirlineCode": AIRLINE_IATA,
        **filters[direction],
    }


def _raise_api_error(response: requests.Response, page_number: int) -> None:
    """Une page manquante après la première rend la collecte incomplète."""
    status = response.status_code
    try:
        errors = response.json().get("errors", [])
        details = [error for error in errors if isinstance(error, dict)]
    except (ValueError, AttributeError, TypeError):
        message = "Réponse API non exploitable"
    else:
        names = [error.get("name") for error in details]
        if status == 404 and page_number == 0 and "FLIGHT NOT FOUND" in names:
            raise NoDataError("Aucun vol disponible pour cette requête")
        if status == 416 and "INVALID RANGE" in names:
            raise OutOfRangeError("Date hors de la période accessible")

        message = " | ".join(str(error.get("description", "")) for error in details)
        if not message:
            message = "Aucune description disponible"

    message = message.replace(KLM_API_KEY, "***")[:500]
    logger.error("API AF-KLM | HTTP %s | %s", status, message)
    raise RuntimeError(f"HTTP {status} | {message}")


class AirFranceKLM:
    """Extraction des vols avec pagination et limitation du débit."""

    def __init__(self):

        if not KLM_API_KEY:
            raise ValueError("Clé API Air France-KLM absente")

        self.headers = {
            "API-Key": KLM_API_KEY,
            "Accept": "application/hal+json",
            "Accept-Language": "en-GB",
        }

    def _get(self, params: dict) -> dict:
        """Réessaie uniquement les erreurs réseau et les pannes temporaires du serveur."""
        for attempt in range(API_MAX_RETRIES + 1):
            last_attempt = attempt == API_MAX_RETRIES
            try:
                response = afklm_get(
                    AFKLM_BASE_URL, headers=self.headers, params=params, timeout=API_TIMEOUT
                )
            except (requests.Timeout, requests.ConnectionError) as error:
                if last_attempt:
                    raise
                logger.warning("Erreur réseau : %s", type(error).__name__)
            else:
                if response.status_code == 200:
                    return response.json()
                if last_attempt or response.status_code not in (500, 502, 503, 504):
                    _raise_api_error(response, params.get("pageNumber", 0))

            delay = 2 ** (attempt + 1)
            logger.warning("Nouvelle tentative dans %s secondes", delay)
            time.sleep(delay)

        raise RuntimeError("Échec des appels API")

    def fetch_day(self, day: str, direction: str) -> list:
        """Récupère tous les vols d'une journée UTC."""

        params = flight_params(day, direction)

        flights_by_id = {}
        page_number = 0

        logger.info("Début extraction | %s | %s", day, direction)

        while True:
            data = self._get({**params, "pageNumber": page_number})

            page = data["page"]
            page_flights = data["operationalFlights"]

            if page_number == 0:
                total = page["fullCount"]
                total_pages = page["totalPages"]

            if (
                page["pageNumber"] != page_number
                or page["fullCount"] != total
                or page["totalPages"] != total_pages
                or page["pageCount"] != len(page_flights)
                or (total and (not page_flights or total_pages < 1))
            ):
                raise ValueError(f"Pagination incohérente : page {page_number}")

            for flight in page_flights:
                flight_id = flight.get("id")

                if not flight_id:
                    raise ValueError("Identifiant de vol absent")

                if flight_id in flights_by_id:
                    raise ValueError(f"Vol dupliqué : {flight_id}")

                flights_by_id[flight_id] = flight

            logger.info(
                "%s | %s | Page %s/%s | %s/%s vols",
                day,
                direction,
                page_number + 1,
                total_pages,
                len(flights_by_id),
                total,
            )

            page_number += 1

            if page_number >= total_pages:
                break

        if len(flights_by_id) != total:
            raise ValueError(f"Extraction incomplète : {len(flights_by_id)}/{total}")

        logger.info("Extraction terminée : %s vols", len(flights_by_id))

        return list(flights_by_id.values())
