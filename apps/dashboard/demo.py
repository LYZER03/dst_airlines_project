import numpy as np
import pandas as pd

from apps.dashboard.components import CONDITIONS
from ml.v1.demo import risk_score


def generate_demo_data(n=5000):
    """Jeu de secours pour développer le dashboard hors de la VM."""
    rng = np.random.default_rng(42)
    origins = ["LHR", "AMS", "MAD", "FCO", "FRA", "BCN", "LIS", "MXP", "VIE", "ZRH"]
    ts = pd.date_range("2025-01-01", "2025-09-30", periods=n)
    df = pd.DataFrame(
        {
            "arrival_ts": ts,
            "arrival_hour": ts.hour,
            "day_of_week": ts.day_of_week,
            "month": ts.month,
            "is_weekend": (ts.day_of_week >= 5).astype(int),
            "is_holiday": rng.choice([0, 1], n, p=[0.95, 0.05]),
            "visibility_m": rng.uniform(200, 10000, n),
            "wind_gusts_kmh": rng.gamma(3, 9, n),
            "wind_kmh": rng.gamma(3, 5, n),
            "temp_c": rng.normal(13, 8, n),
            "condition": rng.choice(CONDITIONS, n, p=[0.35, 0.30, 0.20, 0.07, 0.04, 0.04]),
            "hourly_flight_count": rng.poisson(28, n),
            "daily_flight_count": rng.poisson(600, n),
            "duration_min": rng.uniform(60, 240, n),
            "origin_airport": rng.choice(origins, n),
            "icao24": rng.choice([f"39{i:04x}" for i in range(300)], n),
            "delay_minutes": rng.normal(4, 6, n),
        }
    )
    return df


def build_display_targets(df, C):
    """Simulation historique du tableau de bord, uniquement en mode démo."""
    rng = np.random.RandomState(42)
    risk = risk_score(df, df, C)
    df["is_delayed"] = (risk >= np.percentile(risk, 77)).astype(int)

    base = df[C["delay"]].values if C["delay"] else np.zeros(len(df))
    noise = np.where(
        df["is_delayed"] == 1,
        rng.exponential(scale=18, size=len(df)) + 10,
        rng.uniform(-8, 12, size=len(df)),
    )
    df["delay_min"] = np.clip(base + noise * df["is_delayed"] * 0.7, -15, 120)
    return df
