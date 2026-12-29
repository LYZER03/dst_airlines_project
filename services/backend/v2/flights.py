"""Consultation des mouvements CDG 2026, sans modification de l'API historique."""

from contextlib import contextmanager
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from psycopg2.extras import RealDictCursor

from services.backend.auth import get_current_user
from services.backend.v2.database import get_gold_connection
from services.backend.v2.schemas import FlightPage, MovementDetail, Weather
from shared.api_v2 import Direction

router = APIRouter(
    responses={
        401: {"description": "Jeton absent, invalide ou expiré"},
        403: {"description": "Authentification Bearer requise"},
        503: {"description": "Base Gold de test indisponible"},
    },
    prefix="/v2/flights",
    tags=["Vols CDG 2026"],
    dependencies=[Depends(get_current_user)],
)

# Ouvrir la transaction seulement après authentification et validation des paramètres.
gold_session = contextmanager(get_gold_connection)
FIELDS = """
    movement_id, target_date, direction, flight_id, airline, flight_number,
    departure_airport, arrival_airport, aircraft_type, scheduled_utc, actual_utc,
    delay_minutes, is_delayed, is_eligible, exclusion_reason
"""
SCOPE = """
    FROM dst_gold.gold_movements
    WHERE airport = 'CDG' AND source = 'airfrance_klm'
      AND target_date BETWEEN DATE '2026-01-01' AND DATE '2026-12-31'
"""


@router.get(
    "",
    response_model=FlightPage,
    summary="Lister les mouvements à CDG",
)
def list_flights(
    date_from: date | None = None,
    date_to: date | None = None,
    direction: Direction | None = None,
    departure_airport: str | None = Query(None, pattern="^[A-Z]{3}$"),
    arrival_airport: str | None = Query(None, pattern="^[A-Z]{3}$"),
    flight_number: str | None = Query(None, pattern="^[A-Za-z0-9]{1,12}$"),
    is_eligible: bool | None = None,
    is_delayed: bool | None = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0, le=9223372036854775807),
):
    """Dates AF-KLM inclusives. Sans filtre, les mouvements exclus restent visibles."""
    if any(day.year != 2026 for day in (date_from, date_to) if day is not None):
        raise HTTPException(422, "Dates limitées à 2026")
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "Intervalle de dates inversé")
    filters = (
        ("target_date >= %s", date_from),
        ("target_date <= %s", date_to),
        ("direction = %s", direction),
        ("departure_airport = %s", departure_airport),
        ("arrival_airport = %s", arrival_airport),
        ("flight_number = %s", flight_number),
        ("is_eligible = %s", is_eligible),
        ("is_delayed = %s", int(is_delayed) if is_delayed is not None else None),
    )
    where = SCOPE
    values = []
    for clause, value in filters:
        if value is not None:
            where += " AND " + clause
            values.append(value)
    with gold_session() as conn, conn.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute("SELECT COUNT(*) AS total " + where, values)
        total = cursor.fetchone()["total"]
        cursor.execute(
            "SELECT " + FIELDS + where
            + " ORDER BY scheduled_utc ASC NULLS LAST, movement_id ASC LIMIT %s OFFSET %s",
            [*values, limit, offset],
        )
        rows = cursor.fetchall()
    return {"limit": limit, "offset": offset, "total": total, "data": rows}


@router.get(
    "/{movement_id}",
    response_model=MovementDetail,
    summary="Consulter un mouvement, sa météo et son rapprochement OpenSky",
    responses={404: {"description": "Mouvement introuvable"}},
)
def flight_detail(movement_id: int = Path(..., gt=0, le=9223372036854775807)):
    """Météo de l'heure prévue et statut du rapprochement rétrospectif OpenSky."""
    with gold_session() as conn, conn.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute(
            "SELECT " + FIELDS + """,
                runway_utc, date_trunc('hour', scheduled_utc, 'UTC') AS scheduled_hour_utc,
                weather_status, weather_missing, weather,
                opensky ->> 'match_status' AS opensky_match_status,
                opensky ->> 'import_status' AS opensky_import_status,
                opensky ->> 'callsign' AS callsign, opensky ->> 'icao24' AS icao24
            """ + SCOPE + " AND movement_id = %s",
            (movement_id,),
        )
        result = cursor.fetchone()
    if result is None:
        raise HTTPException(404, "Mouvement introuvable")
    row = dict(result)
    weather = row.pop("weather")
    row["weather_observation"] = {
        "scheduled_hour_utc": row.pop("scheduled_hour_utc"),
        "weather_status": row.pop("weather_status"),
        "weather_missing": row.pop("weather_missing"),
        "weather": {field: weather.get(field) for field in Weather.model_fields},
    }
    return row
