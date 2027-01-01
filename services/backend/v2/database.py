"""Adapter les erreurs du lecteur Gold au contrat HTTP de l’API V2."""

from collections.abc import Iterator

from fastapi import HTTPException, status
from psycopg2.extensions import connection
from psycopg2.extras import RealDictCursor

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


def validate_dates(date_from, date_to):
    if any(day.year != 2026 for day in (date_from, date_to) if day is not None):
        raise HTTPException(422, "Dates limitées à 2026")
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "Intervalle de dates inversé")


def fetch_page(session, columns, source, order, values, page):
    """Réutiliser les mêmes filtres pour le total et la page dans une seule transaction."""
    limit, offset = page
    with session() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT COUNT(*) AS total " + source, values)
        total = cur.fetchone()["total"]
        cur.execute(
            f"SELECT {columns} {source} ORDER BY {order} LIMIT %s OFFSET %s",
            [*values, limit, offset],
        )
        return {"limit": limit, "offset": offset, "total": total, "data": cur.fetchall()}
