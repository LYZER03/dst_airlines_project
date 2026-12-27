"""Indicateurs Gold CDG. Taux en fractions et retards signés en minutes."""

from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg2.extras import RealDictCursor

from services.backend.auth import get_current_user
from services.backend.v2.database import get_gold_connection
from services.backend.v2.schemas import DailyStats, HourlyTraffic, Overview, Page, RouteStats
from shared.api_v2 import Direction

router = APIRouter(
    responses={
        401: {"description": "Jeton absent, invalide ou expiré"},
        403: {"description": "Authentification Bearer requise"},
        503: {"description": "Base Gold de test indisponible"},
    },
    prefix="/v2/stats",
    tags=["Indicateurs CDG 2026"],
    dependencies=[Depends(get_current_user)],
)
gold_session = contextmanager(get_gold_connection)


class DailyPage(Page):
    data: list[DailyStats]


class RoutePage(Page):
    data: list[RouteStats]


class TrafficPage(Page):
    data: list[HourlyTraffic]


def _filters(
    date_from: date | None = None,
    date_to: date | None = None,
    direction: Direction | None = None,
):
    if any(day.year != 2026 for day in (date_from, date_to) if day is not None):
        raise HTTPException(422, "Dates limitées à 2026")
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "Intervalle de dates inversé")
    return date_from, date_to, direction


def _where(filters, *, hourly=False):
    first, last, side = filters
    first = first or date(2026, 1, 1)
    end = (last or date(2026, 12, 31)) + timedelta(days=1)
    field = "scheduled_hour_utc" if hourly else "target_date"
    if hourly:
        first = datetime.combine(first, time.min, tzinfo=timezone.utc)
        end = datetime.combine(end, time.min, tzinfo=timezone.utc)
    sql = f" WHERE {field} >= %s AND {field} < %s"
    values = [first, end]
    if side is not None:
        sql += " AND direction = %s"
        values.append(side)
    return sql, values


def _paging(limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0, le=2**63 - 1)):
    return limit, offset


def _page(columns, source, order, values, page):
    limit, offset = page
    with gold_session() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT COUNT(*) AS total " + source, values)
        total = cur.fetchone()["total"]
        cur.execute(
            f"SELECT {columns} {source} ORDER BY {order} LIMIT %s OFFSET %s",
            [*values, limit, offset],
        )
        return {"limit": limit, "offset": offset, "total": total, "data": cur.fetchall()}


@router.get(
    "/overview",
    response_model=Overview,
    summary="Résumer les retards et les annulations",
)
def overview(filters=Depends(_filters)):
    """Calcul sur les mouvements individuels. Sans cible, le taux et la moyenne valent null."""
    where, values = _where(filters)
    query = """
        SELECT COUNT(*) AS total_movements,
               COUNT(*) FILTER (WHERE is_eligible) AS eligible_movements,
               COUNT(*) FILTER (WHERE exclusion_reason = 'cancelled') AS cancelled_movements,
               COUNT(*) FILTER (WHERE is_eligible AND is_delayed = 1) AS delayed_movements,
               AVG(is_delayed::double precision) FILTER (WHERE is_eligible) AS delay_rate,
               AVG(delay_minutes) FILTER (WHERE is_eligible) AS avg_delay_minutes
        FROM dst_gold.gold_movements
    """
    with gold_session() as conn, conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute(query + where, values)
        return cur.fetchone()


@router.get(
    "/daily",
    response_model=DailyPage,
    summary="Comparer les journées par sens de vol",
)
def daily(filters=Depends(_filters), page=Depends(_paging)):
    """Une ligne par journée AF-KLM et direction observées."""
    where, values = _where(filters)
    return _page(
        "target_date, direction, total_movements, eligible_movements, cancelled_movements, "
        "delayed_movements, delay_rate, avg_delay_minutes",
        "FROM dst_gold.gold_daily_kpis" + where,
        "target_date, direction",
        values,
        page,
    )


@router.get(
    "/routes",
    response_model=RoutePage,
    summary="Consulter les retards par trajet et par jour",
)
def routes(
    filters=Depends(_filters),
    page=Depends(_paging),
    departure_airport: str | None = Query(None, pattern="^[A-Z]{3}$"),
    arrival_airport: str | None = Query(None, pattern="^[A-Z]{3}$"),
):
    """Statistiques journalières des trajets identifiés disposant de cibles."""
    where, values = _where(filters)
    if departure_airport:
        where += " AND departure_airport = %s"
        values.append(departure_airport)
    if arrival_airport:
        where += " AND arrival_airport = %s"
        values.append(arrival_airport)
    return _page(
        "target_date, direction, departure_airport, arrival_airport, eligible_movements, "
        "delayed_movements, delay_rate, avg_delay_minutes, median_delay_minutes",
        "FROM dst_gold.gold_route_stats" + where,
        "target_date, direction, departure_airport, arrival_airport",
        values,
        page,
    )


@router.get(
    "/traffic",
    response_model=TrafficPage,
    summary="Compter les mouvements prévus par heure UTC",
)
def traffic(filters=Depends(_filters), page=Depends(_paging)):
    """Trafic prévu AF-KLM. Dates de filtrage en UTC, sans remplissage des heures absentes."""
    where, values = _where(filters, hourly=True)
    return _page(
        "scheduled_hour_utc, direction, scheduled_movements",
        "FROM dst_gold.gold_hourly_traffic" + where,
        "scheduled_hour_utc, direction",
        values,
        page,
    )
