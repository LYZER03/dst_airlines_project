"""Variables communes au notebook et au pipeline ML."""

import numpy as np
import pandas as pd


def find_col(df, *candidates):
    """Retourne le premier nom de colonne trouvé dans df, sinon None.
    Le pipeline supporte deux conventions de nommage (build_gold.py / CSV préfixé)."""
    for c in candidates:
        if c in df.columns:
            return c
    return None


def map_columns(df):
    cols = {
        "ts": find_col(df, "arrival_ts", "timestamp"),
        "hour": find_col(df, "arrival_hour", "fi_arrival_hour"),
        "visibility": find_col(df, "visibility_m", "w_visibility_m"),
        "gusts": find_col(df, "wind_gusts_kmh", "w_wind_gusts_kmh"),
        "wind": find_col(df, "wind_kmh", "w_wind_kmh"),
        "temp": find_col(df, "temp_c", "w_temp_c"),
        "condition": find_col(df, "condition", "w_condition"),
        "hourly": find_col(df, "hourly_flight_count", "ctx_hourly_flight_count"),
        "daily": find_col(df, "daily_flight_count", "ctx_daily_flight_count"),
        "dow": find_col(df, "day_of_week", "t_day_of_week"),
        "month": find_col(df, "month", "t_month"),
        "weekend": find_col(df, "is_weekend", "t_is_weekend"),
        "holiday": find_col(df, "is_holiday", "t_is_holiday"),
        "duration": find_col(df, "duration_min", "fi_duration_min"),
        "origin": find_col(df, "origin_airport", "metadata.origin_airport"),
        "icao24": find_col(df, "icao24", "metadata.icao24"),
        "delay": find_col(df, "delay_minutes", "fi_delay_minutes"),
    }
    return cols


def split_periods(df, columns, year=2025):
    ts = columns["ts"]
    if not ts:
        raise ValueError("Horodatage manquant")
    df = df.copy()
    df[ts] = pd.to_datetime(df[ts], utc=True)
    df = df.sort_values(ts, kind="stable").reset_index(drop=True)
    start = pd.Timestamp(year, 1, 1, tz="UTC")
    cutoff = pd.Timestamp(year, 9, 1, tz="UTC")
    end = pd.Timestamp(year, 10, 1, tz="UTC")
    train = df.loc[(df[ts] >= start) & (df[ts] < cutoff)].copy()
    test = df.loc[(df[ts] >= cutoff) & (df[ts] < end)].copy()
    if train.empty or test.empty:
        raise ValueError("Période vide en entraînement ou en test")
    return train, test


def historical_rate(df, ts, key, days, target):
    """Fenêtre [t - durée, t[. Les vols simultanés sont exclus ensemble."""
    if not key:
        return pd.Series(0.0, index=df.index)
    known = df[[ts, key]].copy()
    known["_target"] = target
    # Une ligne par groupe et instant pour éviter tout décalage entre index.
    grouped = known.groupby([key, ts], observed=True)["_target"].agg(["sum", "count"])
    if grouped.empty:
        return pd.Series(0.0, index=df.index)
    history = grouped.reset_index().set_index(ts).groupby(key, observed=True)[["sum", "count"]]
    totals = history.rolling(f"{days}D", closed="left").sum()
    rates = totals["sum"] / totals["count"].replace(0, np.nan)
    values = rates.reindex(pd.MultiIndex.from_frame(known[[key, ts]])).fillna(0.0)
    return pd.Series(values.to_numpy(), index=df.index)


def add_operational_features(df, C):
    """Calcul identique pour les lots historiques et une ligne de prédiction."""
    # Encodage cyclique : 23h et 0h sont voisines, le sin/cos les rapproche
    if C["hour"]:
        df["arrival_hour_sin"] = np.sin(2 * np.pi * df[C["hour"]] / 24)
        df["arrival_hour_cos"] = np.cos(2 * np.pi * df[C["hour"]] / 24)
    if C["dow"]:
        df["day_sin"] = np.sin(2 * np.pi * df[C["dow"]] / 7)
        df["day_cos"] = np.cos(2 * np.pi * df[C["dow"]] / 7)
    if C["month"]:
        df["month_sin"] = np.sin(2 * np.pi * df[C["month"]] / 12)
        df["month_cos"] = np.cos(2 * np.pi * df[C["month"]] / 12)

    # Flags opérationnels CDG
    df["is_lvp"] = (df[C["visibility"]] < 600).astype(int) if C["visibility"] else 0
    df["is_high_wind"] = (df[C["gusts"]] > 55).astype(int) if C["gusts"] else 0
    df["is_peak_hour"] = (
        df[C["hour"]].isin([6, 7, 8, 9, 17, 18, 19, 20]).astype(int) if C["hour"] else 0
    )

    return df


def build_features(train, test, C):
    df = pd.concat([train, test], ignore_index=True)
    # Les étiquettes du test restent masquées, y compris pour les vols de fin septembre.
    target = df["is_delayed_sim"].where(df.index < len(train))
    add_operational_features(df, C)
    for name, key, days in [
        ("aircraft_delay_rate_7d", C["icao24"], 7),
        ("route_delay_rate_30d", C["origin"], 30),
    ]:
        df[name] = historical_rate(df, C["ts"], key, days, target)
    return df.iloc[: len(train)].copy(), df.iloc[len(train) :].copy()


def define_feature_sets(df, C):
    num_features = [
        c
        for c in [
            C["visibility"],
            C["gusts"],
            C["wind"],
            C["temp"],
            C["hourly"],
            C["daily"],
            C["hour"],
            C["duration"],
            "arrival_hour_sin",
            "arrival_hour_cos",
            "day_sin",
            "day_cos",
            "month_sin",
            "month_cos",
            "aircraft_delay_rate_7d",
            "route_delay_rate_30d",
        ]
        if c is not None and c in df.columns
    ]

    bool_features = [
        c
        for c in [
            C["weekend"],
            C["holiday"],
            "is_lvp",
            "is_high_wind",
            "is_peak_hour",
        ]
        if c is not None and c in df.columns
    ]

    cat_ordinal = [C["condition"]] if C["condition"] and C["condition"] in df.columns else []
    cat_ohe = [C["origin"]] if C["origin"] and C["origin"] in df.columns else []

    return num_features, bool_features, cat_ordinal, cat_ohe
