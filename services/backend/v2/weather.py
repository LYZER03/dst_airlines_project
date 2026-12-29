"""Observations météo historiques associées aux mouvements de CDG."""

from contextlib import contextmanager
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg2.extras import RealDictCursor

from services.backend.auth import get_current_user
from services.backend.v2.database import get_gold_connection
from services.backend.v2.schemas import Weather, WeatherObservation
from shared.api_v2 import Contract, Day

router = APIRouter(
    responses={
        401: {"description": "Jeton absent, invalide ou expiré"},
        403: {"description": "Authentification Bearer requise"},
        503: {"description": "Base Gold de test indisponible"},
    },
    prefix="/v2",
    tags=["Météo CDG 2026"],
    dependencies=[Depends(get_current_user)],
)
gold_session = contextmanager(get_gold_connection)

UNITS = {
    "temperature_2m": "°C",
    "precipitation": "mm",
    "wind_speed_10m": "km/h",
    "wind_gusts_10m": "km/h",
    "weather_code": "wmo code",
    "snowfall": "cm",
    "cloud_cover": "%",
    "cloud_cover_low": "%",
    "relative_humidity_2m": "%",
    "visibility": "m",
}

QUERY = """
    SELECT DISTINCT date_trunc('hour', scheduled_utc, 'UTC') AS scheduled_hour_utc,
           weather_status, weather_missing, weather - 'bronze_id' AS weather
    FROM dst_gold.gold_movements
    WHERE airport = 'CDG' AND source = 'airfrance_klm'
      AND scheduled_utc >= %s AND scheduled_utc < %s
    ORDER BY scheduled_hour_utc
"""


class WeatherReport(Contract):
    airport: Literal["CDG"] = "CDG"
    timezone: Literal["UTC"] = "UTC"
    day: Day
    units: dict[str, str]
    data: list[WeatherObservation]


def _observations(rows):
    by_hour = {}
    for row in rows:
        try:
            values = row["weather"]
            if not isinstance(values, dict):
                raise ValueError
            weather = Weather(**{name: values.get(name) for name in Weather.model_fields})
            missing = sorted(name for name, value in weather.model_dump().items() if value is None)
            if set(missing) != set(row["weather_missing"]):
                raise ValueError
            status = row["weather_status"]
            if status == "missing":
                if len(missing) != len(Weather.model_fields):
                    raise ValueError
            elif status != ("partial" if set(missing) - {"visibility"} else "complete"):
                raise ValueError
            item = WeatherObservation(
                scheduled_hour_utc=row["scheduled_hour_utc"],
                weather_status=status,
                weather_missing=missing,
                weather=weather,
            )
        except (KeyError, TypeError, ValueError):
            raise HTTPException(503, "Observation météo Gold incohérente") from None
        hour = item.scheduled_hour_utc
        if hour is None or (hour in by_hour and by_hour[hour] != item):
            raise HTTPException(503, "Observations météo Gold contradictoires")
        by_hour[hour] = item
    return [by_hour[key] for key in sorted(by_hour)]


@router.get(
    "/weather",
    response_model=WeatherReport,
    summary="Consulter la météo historique par heure UTC à CDG",
    responses={503: {"description": "Base indisponible ou observations incohérentes"}},
)
def weather_by_day(
    day: date = Query(..., description="Date UTC de l'horaire prévu à CDG en 2026"),
    hour: int | None = Query(None, ge=0, le=23, description="Heure UTC facultative"),
):
    """Météo historique des heures représentées dans Gold, sans appel fournisseur.

    Une liste vide indique qu'aucun mouvement ne couvre le créneau demandé.
    Le statut missing signale une heure présente sans météo associée.
    La visibilité est facultative dans le profil archive_v2.
    """
    if day.year != 2026:
        raise HTTPException(422, "Date limitée à 2026")
    start = datetime.combine(day, time(hour or 0), tzinfo=UTC)
    end = start + timedelta(hours=24 if hour is None else 1)
    with gold_session() as conn, conn.cursor(cursor_factory=RealDictCursor) as cursor:
        cursor.execute(QUERY, (start, end))
        rows = cursor.fetchall()
    return WeatherReport(day=day, units=UNITS, data=_observations(rows))
