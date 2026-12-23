"""Vérification de la pagination Air France-KLM."""

from pipelines.batch.extractors.airfrance_klm import AirFranceKLM, flight_params
from shared.afklm_http import afklm_get, QuotaExceeded
from shared.config import AFKLM_BASE_URL, API_TIMEOUT, KLM_API_KEY
from shared.logger import get_logger

logger = get_logger(__name__)


def main():

    headers = AirFranceKLM().headers
    params = flight_params("2026-12-21", "arrival")

    tests = [
        {},
        {"pageNumber": 1},
        {"page": 1}
    ]

    first_page_ids = set()

    for index, pagination in enumerate(tests):

        logger.info("=" * 50)
        logger.info("Paramètres pagination : %s", pagination)

        response = afklm_get(
            AFKLM_BASE_URL,
            headers=headers,
            params={**params, **pagination},
            timeout=API_TIMEOUT
        )

        logger.info("HTTP Status : %s", response.status_code)

        if response.status_code in (401, 403):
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
    try:
        main()
    except QuotaExceeded as error:
        logger.warning("Diagnostic suspendu : %s", error)
        raise SystemExit(75)
