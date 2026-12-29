"""Modèles CDG 2026. Aucun ajustement à l'import ni accès aux bases."""

from dataclasses import dataclass

import numpy as np
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.pipeline import Pipeline

from pipelines.batch.gold.features import MODEL_COLUMNS

from .extract import Dataset
from .preprocessing import TemporalSplit, build_preprocessor

SEED = 42


def logistic_params(*values):
    """Garder la même régularisation sur les deux API scikit-learn."""
    if "alpha" in LogisticRegression().get_params():
        return {"model__alpha": [1.0 / c for c in values]}
    return {"model__C": list(values)}


@dataclass(frozen=True)
class Candidates:
    classifiers: dict[str, Pipeline]
    regressors: dict[str, Pipeline]


def _pipeline(model, *, include_month=True):
    # Aucun partage de transformateur ajusté entre modèles ou fenêtres temporelles.
    prep = build_preprocessor(include_month=include_month)
    return Pipeline([("prep", prep), ("model", model)])


def build_candidates(*, include_xgboost=True, seed=SEED):
    """Construire des pipelines neufs pour un seul pli temporel."""
    classifiers = {
        "dummy": DummyClassifier(strategy="prior"),
        "logistic": LogisticRegression(max_iter=2000, random_state=seed),
        "random_forest": RandomForestClassifier(
            n_estimators=200, min_samples_leaf=5, random_state=seed, n_jobs=1
        ),
    }
    regressors = {
        "dummy": DummyRegressor(strategy="median"),
        "ridge": Ridge(alpha=1.0),
        "random_forest": RandomForestRegressor(
            n_estimators=200, min_samples_leaf=5, random_state=seed, n_jobs=1
        ),
    }
    if include_xgboost:
        from xgboost import XGBClassifier, XGBRegressor

        params = dict(
            n_estimators=200,
            max_depth=5,
            learning_rate=0.05,
            tree_method="hist",
            random_state=seed,
            n_jobs=1,
            verbosity=0,
        )
        classifiers["xgboost"] = XGBClassifier(
            objective="binary:logistic", eval_metric="logloss", **params
        )
        regressors["xgboost"] = XGBRegressor(
            objective="reg:squarederror", eval_metric="mae", **params
        )
    return Candidates(
        classifiers={
            name: _pipeline(model, include_month=False) for name, model in classifiers.items()
        },
        regressors={name: _pipeline(model) for name, model in regressors.items()},
    )


def _validate_train(train: Dataset):
    x = train.X
    if x.empty or tuple(x.columns) != MODEL_COLUMNS:
        raise ValueError("Jeu vide ou prédicteurs hors contrat Gold")
    if not x.index.is_unique or any(
        not x.index.equals(obj.index) for obj in (train.metadata, train.y_class, train.y_minutes)
    ):
        raise ValueError("Index d'entraînement incohérents")
    if not train.metadata["decision_utc"].is_monotonic_increasing:
        raise ValueError("Ordre temporel invalide")
    if train.y_class.isna().any() or set(train.y_class.unique()) != {0, 1}:
        raise ValueError("Deux classes binaires requises dans le train")
    if train.y_minutes.isna().any() or not np.isfinite(train.y_minutes).all():
        raise ValueError("Retard non fini")
    if not train.y_class.eq(train.y_minutes.gt(15).astype(int)).all():
        raise ValueError("Classe incompatible avec le seuil strict de 15 minutes")


def fit_candidates(split: TemporalSplit, *, include_xgboost=True, seed=SEED):
    """Ajuster exclusivement sur train. La sélection sur validation relève de P3.6.

    La régression conserve les avances et les retards sans écrêtage.
    Chaque modèle reçoit les neuf prédicteurs Gold, sans identifiant ni cible.
    """
    train = split.train
    _validate_train(train)
    candidates = build_candidates(include_xgboost=include_xgboost, seed=seed)
    for pipeline in candidates.classifiers.values():
        pipeline.fit(train.X, train.y_class)
    for pipeline in candidates.regressors.values():
        pipeline.fit(train.X, train.y_minutes)
    return candidates
