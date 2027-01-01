"""Météo observée rétrospective, à exclure des prédicteurs sans contrôle temporel."""

from math import isfinite

UNITS = {
    "temperature_2m": "°C",
    "precipitation": "mm",
    "wind_speed_10m": "km/h",
    "wind_gusts_10m": "km/h",
    "snowfall": "cm",
    "weather_code": "wmo code",
    "cloud_cover": "%",
    "cloud_cover_low": "%",
    "relative_humidity_2m": "%",
    "visibility": "m",
}


def index_weather(documents):
    days = {}
    for doc in documents:
        day = doc["target_date_str"]
        if day in days:
            raise ValueError(f"Météo dupliquée pour {day}")
        raw = doc.get("raw_data") or {}
        hourly = raw.get("hourly") or {}
        units = raw.get("hourly_units") or {}
        expected = [f"{day}T{h:02d}:00" for h in range(24)]
        if raw.get("utc_offset_seconds") != 0 or hourly.get("time") != expected:
            raise ValueError(f"Heures météo UTC invalides pour {day}")
        rows = [{"bronze_id": doc["_id"]} for _ in expected]
        for name, unit in UNITS.items():
            series = hourly.get(name)
            if series is None:
                series = [None] * 24
            if not isinstance(series, list) or len(series) != 24:
                raise ValueError(f"Longueur invalide pour {day} / {name}")
            for row, value in zip(rows, series, strict=True):
                if value is not None and (
                    units.get(name) != unit or type(value) not in (int, float)
                    or not isfinite(value)
                ):
                    raise ValueError(f"Valeur ou unité invalide pour {day} / {name}")
                row[name] = value
        days[day] = rows
    return days


def attach_weather(row, days):
    scheduled = row["scheduled_utc"]
    hours = days.get(scheduled.date().isoformat()) if scheduled else None
    if hours is None:
        row["weather"] = dict.fromkeys(UNITS)
        row["weather_missing"] = list(UNITS)
        row["weather_status"] = "missing" if scheduled else "no_schedule"
        return

    weather = hours[scheduled.hour].copy()
    missing = [name for name in UNITS if weather[name] is None]
    # La visibilité est facultative dans les archives Open-Meteo.
    missing_required = set(missing) - {"visibility"}
    row["weather"] = weather
    row["weather_missing"] = missing
    row["weather_status"] = "partial" if missing_required else "complete"
