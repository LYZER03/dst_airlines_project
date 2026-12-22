"""Client HTTP Air France-KLM avec gestion des quotas."""

from functools import lru_cache

import requests

from shared.config import (
    AFKLM_DAILY_BUDGET,
    AFKLM_DAILY_LIMIT,
    AFKLM_REQUEST_INTERVAL
)

from shared.database import get_mongo_db

from shared.quota_manager import (
    QuotaManager,
    QuotaExceeded
)


@lru_cache(maxsize=1)
def get_quota() -> QuotaManager:
    """Retourne le gestionnaire de quotas Air France-KLM."""

    return QuotaManager(
        collection=get_mongo_db()["api_usage"],
        source="airfrance_klm",
        budget=AFKLM_DAILY_BUDGET,
        limit=AFKLM_DAILY_LIMIT,
        interval=max(2.0, AFKLM_REQUEST_INTERVAL)
    )


def afklm_get(url, **kwargs):
    """Réserve un crédit puis exécute la requête HTTP."""

    kwargs["allow_redirects"] = False

    get_quota().reserve()

    response = requests.get(url, **kwargs)

    if response.status_code == 429:

        delay = response.headers.get("Retry-After")

        raise QuotaExceeded(
            f"HTTP 429, Retry-After={delay}"
        )

    return response