"""Extraction Gold 2026 pour évaluation rétrospective, sans entraînement."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from psycopg2.extensions import TRANSACTION_STATUS_IDLE

from pipelines.batch.gold.features import MODEL_COLUMNS
from pipelines.batch.gold.load import TEST_DATABASE

# Partir des mouvements éligibles pour détecter les lignes ML absentes.
# Les colonnes de contrôle et les cibles ne sont jamais intégrées à X.
QUERY = """
SELECT m.movement_id, m.target_date, m.scheduled_utc, m.actual_utc,
       m.silver_processed_at, m.delay_minutes, m.is_delayed,
       f.decision_utc, f.feature_version,
       f.direction, f.departure_airport, f.arrival_airport,
       f.scheduled_hour_utc, f.scheduled_isodow_utc, f.scheduled_month_utc,
       f.prior_route_flights, f.prior_route_avg_delay_minutes,
       f.prior_route_delay_rate::double precision AS prior_route_delay_rate,
       (f.scheduled_utc = m.scheduled_utc AND f.direction = m.direction
        AND f.departure_airport IS NOT DISTINCT FROM m.departure_airport
        AND f.arrival_airport IS NOT DISTINCT FROM m.arrival_airport
        AND f.is_delayed = m.is_delayed) AS aligned
FROM dst_gold.gold_movements AS m
LEFT JOIN dst_gold.gold_ml_features_v2 AS f ON f.movement_id = m.movement_id
WHERE m.is_eligible AND m.airport = 'CDG' AND m.source = 'airfrance_klm'
  AND m.target_date >= DATE '2026-01-01' AND m.target_date < DATE '2027-01-01'
ORDER BY f.decision_utc, m.movement_id
"""


@dataclass(frozen=True)
class Dataset:
    X: pd.DataFrame
    y_class: pd.Series
    y_minutes: pd.Series
    metadata: pd.DataFrame


def prepare_dataset(frame, *, horizon_minutes, allow_simulated_history=False):
    """Séparer les prédicteurs, les deux cibles et les dates de validation."""
    if type(horizon_minutes) is not int or horizon_minutes < 0:
        raise ValueError("Horizon entier positif ou nul requis")
    if frame.empty:
        raise ValueError("Aucun mouvement éligible")
    data = frame.copy()
    if data["movement_id"].isna().any() or not data["movement_id"].is_unique:
        raise ValueError("Identifiant absent ou dupliqué")
    if not data["aligned"].eq(True).fillna(False).all():
        raise ValueError("Mouvement Gold sans variables ML concordantes")
    versions = data["feature_version"]
    if versions.isna().any() or versions.nunique() != 1:
        raise ValueError("Version Gold absente ou mixte")
    version = versions.iloc[0]
    if not version.startswith(f"2026.1-h{horizon_minutes}-"):
        raise ValueError("Version incompatible avec l'horizon demandé")
    if "-simlag" in version and allow_simulated_history is not True:
        raise ValueError("Historique simulé non autorisé")
    for field in ("scheduled_utc", "decision_utc", "actual_utc", "silver_processed_at"):
        data[field] = pd.to_datetime(data[field], utc=True, errors="raise")
        if data[field].isna().any():
            raise ValueError(f"Horodatage absent : {field}")
    offsets = data["scheduled_utc"] - data["decision_utc"]
    if not offsets.eq(pd.Timedelta(minutes=horizon_minutes)).all():
        raise ValueError("Horizon incohérent dans Gold")
    minutes = pd.to_numeric(data["delay_minutes"], errors="raise")
    actual_delay = (data["actual_utc"] - data["scheduled_utc"]).dt.total_seconds() / 60
    if not np.isfinite(minutes).all() or not np.allclose(minutes, actual_delay, atol=1e-6, rtol=0):
        raise ValueError("Retard incompatible avec les horaires")
    if not data["is_delayed"].eq(minutes.gt(15).astype(int)).fillna(False).all():
        raise ValueError("Classe de retard incohérente")
    for field in ("prior_route_flights", "prior_route_avg_delay_minutes", "prior_route_delay_rate"):
        data[field] = pd.to_numeric(data[field], errors="raise").astype(float)
    data["delay_minutes"] = minutes
    data = data.sort_values(["decision_utc", "movement_id"]).reset_index(drop=True)
    metadata = data[
        [
            "movement_id",
            "target_date",
            "scheduled_utc",
            "decision_utc",
            "actual_utc",
            "silver_processed_at",
            "feature_version",
        ]
    ].copy()
    # Permettra d'écarter les cibles encore inconnues à chaque coupure temporelle.
    metadata["label_available_utc"] = metadata["actual_utc"].where(
        metadata["actual_utc"] >= metadata["silver_processed_at"], metadata["silver_processed_at"]
    )
    return Dataset(
        X=data.loc[:, list(MODEL_COLUMNS)].copy(),
        y_class=data["is_delayed"].astype("int8"),
        y_minutes=data["delay_minutes"].astype(float),
        metadata=metadata,
    )


def extract_dataset(connection, *, horizon_minutes, allow_simulated_history=False):
    """Connexion psycopg2 dédiée, fournie et fermée par l'appelant."""
    if connection.closed or connection.autocommit or connection.info.dbname != TEST_DATABASE:
        raise ValueError("Connexion de test sans autocommit requise")
    if connection.get_transaction_status() != TRANSACTION_STATUS_IDLE:
        raise ValueError("Transaction déjà active")
    with connection:
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute("SELECT current_database()")
            if cursor.fetchone()[0] != TEST_DATABASE:
                raise ValueError("Base de test requise")
            cursor.execute(QUERY)
            frame = pd.DataFrame.from_records(
                cursor.fetchall(), columns=[col.name for col in cursor.description]
            )
    return prepare_dataset(
        frame,
        horizon_minutes=horizon_minutes,
        allow_simulated_history=allow_simulated_history,
    )
