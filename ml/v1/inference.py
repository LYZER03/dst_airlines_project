"""Contrat de prédiction partagé entre Dash et FastAPI."""

import json
import logging

import joblib
import pandas as pd

from ml.v1.features import add_operational_features, map_columns
from shared.config import CLASSIFIER_PATH, META_PATH


def load_classifier():
    """Sans modèle utilisable, Dash garde son heuristique et l'API signale 503."""
    if not CLASSIFIER_PATH.is_file():
        return None, None
    try:
        model = joblib.load(CLASSIFIER_PATH)
        if not META_PATH.is_file():
            return model, None
        meta = json.loads(META_PATH.read_text(encoding="utf-8"))
        names = meta["all_features"]
        if set(names) - meta["defaults"].keys() or not isinstance(meta["columns"], dict):
            raise ValueError("Métadonnées incomplètes")
        if list(getattr(model, "feature_names_in_", names)) != names:
            raise ValueError("Colonnes incompatibles avec le modèle")
        return model, meta
    except Exception:
        logging.getLogger(__name__).exception("Modèle ou métadonnées indisponibles")
        return None, None


def feature_row(flight, meta, model=None):
    """Les champs fournis priment sur les médianes et modes d'entraînement."""
    defaults = {
        "wind_kmh": 15.0,
        "temp_c": 15.0,
        "daily_flight_count": 500,
        "duration_min": 120,
        "origin_airport": "UNKNOWN",
        "is_holiday": 0,
    }
    row = dict(meta["defaults"]) if meta else defaults
    columns = meta["columns"] if meta else {}
    day = flight.get("day_of_week")
    day = 0 if day is None else day
    values = {
        "hour": ("arrival_hour", flight["arrival_hour"]),
        "dow": ("day_of_week", day),
        "month": ("month", flight.get("month") or 6),
        "hourly": ("hourly_flight_count", flight["hourly_flight_count"]),
        "visibility": ("visibility_m", flight["visibility_m"]),
        "gusts": ("wind_gusts_kmh", flight["wind_gusts_kmh"]),
        "weekend": ("is_weekend", int(day >= 5)),
        "origin": ("origin_airport", flight.get("origin_airport") or None),
        "condition": ("condition", flight.get("condition")),
    }
    for key, (name, value) in values.items():
        if value is not None:
            row[columns.get(key) or name] = value
    for name in ("route_delay_rate_30d", "aircraft_delay_rate_7d"):
        if flight.get(name) is not None:
            row[name] = flight[name]
    frame = pd.DataFrame([row])
    add_operational_features(frame, map_columns(frame))
    if meta:
        return frame[meta["all_features"]]
    if hasattr(model, "feature_names_in_"):
        return frame[list(model.feature_names_in_)]
    # Ancien classifieur sans noms de colonnes. Conserver son ordre positionnel.
    return frame[
        [
            "wind_kmh",
            "temp_c",
            "daily_flight_count",
            "duration_min",
            "origin_airport",
            "hourly_flight_count",
            "visibility_m",
            "route_delay_rate_30d",
            "aircraft_delay_rate_7d",
            "wind_gusts_kmh",
            "arrival_hour",
            "arrival_hour_sin",
            "arrival_hour_cos",
            "day_sin",
            "day_cos",
            "month_sin",
            "month_cos",
            "is_lvp",
            "is_high_wind",
            "is_peak_hour",
            "is_weekend",
            "is_holiday",
        ]
    ]


def predict(model, frame):
    return bool(model.predict(frame)[0]), float(model.predict_proba(frame)[0][1])
