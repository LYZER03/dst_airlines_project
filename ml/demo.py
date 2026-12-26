"""Cibles synthétiques réservées aux expériences du livrable 5."""

import numpy as np
import pandas as pd


def demo_targets(train, test, C):
    rng = np.random.default_rng(42)
    df = pd.concat([train, test], ignore_index=True)
    risk = risk_score(df, train, C)

    # Aléas opérationnels non observés (rotations, ATC, technique) :
    # évite une cible parfaitement déterministe vis-à-vis des features
    risk += rng.normal(0, 0.08, len(df))

    threshold = np.percentile(risk[: len(train)], 77)
    df["is_delayed_sim"] = (risk >= threshold).astype(int)

    # Cible de régression : retard en base + bruit réaliste
    base = df[C["delay"]].values if C["delay"] else np.zeros(len(df))
    noise = np.where(
        df["is_delayed_sim"] == 1,
        np.random.default_rng(43).exponential(scale=18, size=len(df)) + 10,
        np.random.default_rng(44).uniform(-8, 12, size=len(df)),
    )
    df["delay_minutes_ml"] = np.clip(base + noise * df["is_delayed_sim"] * 0.7, -15, 120)

    return df.iloc[: len(train)].copy(), df.iloc[len(train) :].copy()


def risk_score(df, train, C):
    risk = np.zeros(len(df))

    # Visibilité : LVP (Low Visibility Procedure) sous 600 m à CDG
    if C["visibility"]:
        risk += (df[C["visibility"]] < 600).astype(float) * 0.40
        risk += ((df[C["visibility"]] >= 600) & (df[C["visibility"]] < 1500)).astype(float) * 0.20

    # Rafales : > 70 km/h on approche des limites opérationnelles
    if C["gusts"]:
        risk += (df[C["gusts"]] > 70).astype(float) * 0.25
        risk += ((df[C["gusts"]] > 50) & (df[C["gusts"]] <= 70)).astype(float) * 0.10

    if C["condition"]:
        risk += df[C["condition"]].isin(["Foggy", "Snowy", "Stormy"]).astype(float) * 0.15

    # Saturation du trafic à CDG (au-delà du 90e percentile : retards en cascade)
    if C["hourly"]:
        q75 = train[C["hourly"]].quantile(0.75)
        q90 = train[C["hourly"]].quantile(0.90)
        risk += (df[C["hourly"]] >= q90).astype(float) * 0.30
        risk += ((df[C["hourly"]] >= q75) & (df[C["hourly"]] < q90)).astype(float) * 0.15

    if C["holiday"]:
        risk += df[C["holiday"]].astype(float) * 0.10
    if C["weekend"]:
        risk += df[C["weekend"]].astype(float) * 0.05

    return risk
