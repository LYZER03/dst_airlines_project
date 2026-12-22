"""Extracteur des vols Air France-KLM."""

import time
from datetime import date

import requests

from shared.config import (
    KLM_API_KEY,
    AFKLM_BASE_URL,
    AFKLM_REQUEST_INTERVAL,
    API_TIMEOUT,
    API_MAX_RETRIES,
    AIRPORT_IATA,
    AIRLINE_IATA,
)

from shared.logger import get_logger


logger = get_logger(__name__)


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

        self.interval = max(2.0, AFKLM_REQUEST_INTERVAL)
        self.next_call = 0.0

    def _get(self, params: dict) -> dict:
        """Exécute une requête avec gestion des erreurs temporaires."""

        for attempt in range(API_MAX_RETRIES + 1):

            # Respect de la limitation API
            wait = self.next_call - time.monotonic()

            if wait > 0:
                time.sleep(wait)

            self.next_call = time.monotonic() + self.interval

            try:
                response = requests.get(
                    AFKLM_BASE_URL,
                    headers=self.headers,
                    params=params,
                    timeout=API_TIMEOUT,
                    allow_redirects=False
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

                # Erreurs serveur temporaires
                retryable = (500, 502, 503, 504)

                if (
                    response.status_code not in retryable
                    or attempt == API_MAX_RETRIES
                ):
                    raise RuntimeError(
                        f"HTTP {response.status_code} | "
                        f"Retry-After : "
                        f"{response.headers.get('Retry-After')}"
                    )

            # Temporisation exponentielle
            delay = 2 ** (attempt + 1)

            logger.warning(
                "Nouvelle tentative dans %s secondes",
                delay
            )

            time.sleep(delay)

        raise RuntimeError("Échec des appels API")

    def fetch_day(self, day: str, direction: str) -> list:
        """Récupère tous les vols d'une journée UTC."""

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

        params = {
            "startRange": f"{day}T00:00:00Z",
            "endRange": f"{day}T23:59:59Z",
            "operatingAirlineCode": AIRLINE_IATA,
            **filters[direction]
        }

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