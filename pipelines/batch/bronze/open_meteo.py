"""Extraction des données météorologiques historiques de CDG."""

from datetime import date

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from shared.config import API_TIMEOUT
from shared.logger import get_logger

logger = get_logger(__name__)
BASE_URL = "https://archive-api.open-meteo.com/v1/archive"
LATITUDE = 49.0097
LONGITUDE = 2.5479
HOURLY_VARIABLES = (
    "temperature_2m",
    "precipitation",
    "wind_speed_10m",
    "wind_gusts_10m",
    "weather_code",
    "snowfall",
    "cloud_cover",
    "cloud_cover_low",
    "relative_humidity_2m",
)


def fetch_day(day: str) -> dict:
    day = date.fromisoformat(day).isoformat()
    params = {
        "latitude": LATITUDE,
        "longitude": LONGITUDE,
        "start_date": day,
        "end_date": day,
        "hourly": ",".join(HOURLY_VARIABLES),
        "timezone": "UTC",
    }
    retries = Retry(
        total=2,
        backoff_factor=1,
        allowed_methods={"GET"},
        status_forcelist=(429, 500, 502, 503, 504),
        raise_on_status=False,
    )
    with requests.Session() as session:
        session.mount("https://", HTTPAdapter(max_retries=retries))
        response = session.get(BASE_URL, params=params, timeout=API_TIMEOUT)
        response.raise_for_status()
        data = response.json()

    hourly = data["hourly"]
    expected = [f"{day}T{hour:02d}:00" for hour in range(24)]
    if data.get("utc_offset_seconds") != 0 or hourly.get("time") != expected:
        raise ValueError(f"{day} : heures UTC incorrectes")
    units = data.get("hourly_units") or {}
    for variable in HOURLY_VARIABLES:
        values = hourly.get(variable)
        if not isinstance(values, list) or len(values) != 24:
            raise ValueError(f"{day} : série incorrecte pour {variable}")
        if not units.get(variable) or units[variable] == "undefined":
            raise ValueError(f"{day} : unité manquante pour {variable}")
        missing = values.count(None)
        if missing == 24:
            raise ValueError(f"{day} : aucune valeur pour {variable}")
        if missing:
            logger.warning("%s | %s | %s valeurs manquantes", day, variable, missing)
    return {"source": "open-meteo", "target_date_str": day, "params": params, "raw_data": data}
