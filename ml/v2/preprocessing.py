"""Découpage par instant de décision et prétraitement sans ajustement automatique."""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

from pipelines.batch.gold.features import MODEL_COLUMNS

from .eda import training_mask
from .extract import Dataset

CATEGORIES = ("direction", "departure_airport", "arrival_airport")
NUMERIC = tuple(name for name in MODEL_COLUMNS if name not in CATEGORIES)


@dataclass(frozen=True)
class TemporalSplit:
    train: Dataset
    validation: Dataset
    test: Dataset
    excluded_train: int
    excluded_validation: int


def _utc(value):
    stamp = pd.Timestamp(value)
    if pd.isna(stamp) or stamp.tzinfo is None:
        raise ValueError("Coupure avec fuseau requise")
    return stamp.tz_convert("UTC")


def _subset(data, mask, name):
    if not mask.any():
        raise ValueError(f"{name} vide après contrôle des dates et des cibles disponibles")
    # Conserver les index initiaux pour auditer les intersections entre périodes.
    return Dataset(
        X=data.X.loc[mask, list(MODEL_COLUMNS)].copy(),
        y_class=data.y_class.loc[mask].copy(),
        y_minutes=data.y_minutes.loc[mask].copy(),
        metadata=data.metadata.loc[mask].copy(),
    )


def split_dataset(data: Dataset, *, validation_start, test_start, simulated_lag_minutes=None):
    """Coupures inclusives à gauche, indépendantes du nombre de journées disponibles.

    Une cible doit être connue avant la période suivante pour servir au réglage.
    Les résultats du test sont réservés à l'évaluation rétrospective finale.
    Ne jamais basculer implicitement sur des disponibilités simulées.
    """
    first, second = _utc(validation_start), _utc(test_start)
    if first >= second:
        raise ValueError("La validation doit commencer avant le test")
    if tuple(data.X.columns) != MODEL_COLUMNS:
        raise ValueError("Colonnes ML inattendues")
    meta = data.metadata
    if meta["movement_id"].isna().any() or not meta["movement_id"].is_unique:
        raise ValueError("Identifiant de mouvement absent ou dupliqué")
    decision = meta["decision_utc"]
    if decision.isna().any() or not decision.is_monotonic_increasing:
        raise ValueError("Décisions absentes ou non triées")
    train = training_mask(data, cutoff_utc=first, simulated_lag_minutes=simulated_lag_minutes)
    known = training_mask(data, cutoff_utc=second, simulated_lag_minutes=simulated_lag_minutes)
    validation = decision.ge(first) & known
    test = decision.ge(second) & meta["actual_utc"].gt(decision)
    return TemporalSplit(
        train=_subset(data, train, "Entraînement"),
        validation=_subset(data, validation, "Validation"),
        test=_subset(data, test, "Test"),
        excluded_train=int((decision.lt(first) & ~train).sum()),
        excluded_validation=int((decision.ge(first) & decision.lt(second) & ~validation).sum()),
    )


def _normalize_nulls(frame):
    # Les colonnes texte issues de PostgreSQL peuvent contenir None ou pd.NA.
    return frame.astype(object).where(frame.notna(), np.nan)


CLOCK = ("scheduled_hour_utc", "scheduled_isodow_utc")


def _cyclic(frame):
    hour = frame[CLOCK[0]].to_numpy(dtype=float)
    day = frame[CLOCK[1]].to_numpy(dtype=float) - 1
    return np.column_stack(
        [
            np.sin(2 * np.pi * hour / 24),
            np.cos(2 * np.pi * hour / 24),
            np.sin(2 * np.pi * day / 7),
            np.cos(2 * np.pi * day / 7),
        ]
    )


def _clock_names(transformer, input_features):
    return ["hour_sin", "hour_cos", "day_sin", "day_cos"]


def build_preprocessor(*, cyclic=False, include_month=True):
    """Transformer neuf variables. Ajuster dans chaque pipeline sur son train uniquement."""
    numeric = Pipeline(
        [
            (
                "impute",
                SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True),
            ),
            ("scale", StandardScaler()),
        ]
    )
    categorical = Pipeline(
        [
            (
                "nulls",
                FunctionTransformer(_normalize_nulls, feature_names_out="one-to-one"),
            ),
            ("impute", SimpleImputer(strategy="constant", fill_value="__MISSING__")),
            ("encode", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
        ]
    )
    # Conserver le contrat Gold à neuf entrées, même sans le mois en classification.
    columns = [c for c in NUMERIC if include_month or c != "scheduled_month_utc"]
    transformers = [
        ("numeric", numeric, columns),
        ("categorical", categorical, list(CATEGORIES)),
    ]
    if cyclic:
        clock = FunctionTransformer(_cyclic, feature_names_out=_clock_names)
        transformers.append(("clock", clock, list(CLOCK)))
    return ColumnTransformer(transformers, remainder="drop")
