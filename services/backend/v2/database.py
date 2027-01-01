"""Adapter les erreurs du lecteur Gold au contrat HTTP de l’API V2."""

from collections.abc import Iterator

from fastapi import HTTPException, status
from psycopg2.extensions import connection

from shared.gold_reader import GoldUnavailable, gold_session


def get_gold_connection() -> Iterator[connection]:
    try:
        with gold_session("dst_airlines_api_v2") as conn:
            yield conn
    except GoldUnavailable:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Base Gold de test indisponible",
        ) from None
