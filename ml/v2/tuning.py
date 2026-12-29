"""Recherche temporelle interne au train, puis sélection sur validation uniquement."""

from dataclasses import dataclass

import numpy as np
from sklearn.metrics import f1_score, make_scorer, mean_absolute_error
from sklearn.model_selection import ParameterGrid, RandomizedSearchCV, TimeSeriesSplit
from sklearn.pipeline import Pipeline

from .eda import training_mask
from .preprocessing import TemporalSplit
from .training import SEED, _validate_train, build_candidates, logistic_params
from .preprocessing import build_preprocessor

SPACES = {
    "dummy": {},
    "logistic": {
        **logistic_params(0.01, 0.1, 1.0, 10.0),
        "model__class_weight": [None, "balanced"],
    },
    "ridge": {"model__alpha": [0.01, 0.1, 1.0, 10.0, 100.0]},
    "random_forest": {
        "model__n_estimators": [100, 200],
        "model__max_depth": [6, 12, None],
        "model__min_samples_leaf": [2, 5, 10],
    },
    "xgboost": {
        "model__n_estimators": [100, 200, 300],
        "model__max_depth": [3, 5, 7],
        "model__learning_rate": [0.03, 0.05, 0.1],
    },
}


@dataclass(frozen=True)
class Selection:
    classifier: Pipeline
    regressor: Pipeline
    classifier_name: str
    regressor_name: str
    scores: list[dict]


def temporal_folds(train, *, n_splits=3, simulated_lag_minutes=None):
    """Indices positionnels par journées de décision UTC, même si les dates sont disjointes."""
    if type(n_splits) is not int or n_splits < 2:
        raise ValueError("Au moins deux plis requis")
    decision = train.metadata["decision_utc"]
    if decision.isna().any() or not decision.is_monotonic_increasing:
        raise ValueError("Décisions absentes ou non triées")
    if not train.metadata["actual_utc"].gt(decision).all():
        raise ValueError("Événement déjà réalisé dans le train")
    days = decision.dt.tz_convert("UTC").dt.normalize()
    unique = days.drop_duplicates().reset_index(drop=True)
    if len(unique) <= n_splits:
        raise ValueError(
            f"Journées insuffisantes : {len(unique)} disponibles, {n_splits + 1} requises"
        )
    folds = []
    for _, future in TimeSeriesSplit(n_splits=n_splits).split(unique):
        start = unique.iloc[future[0]]
        known = training_mask(train, cutoff_utc=start, simulated_lag_minutes=simulated_lag_minutes)
        fit = np.flatnonzero(known.to_numpy())
        score = np.flatnonzero(days.isin(unique.iloc[future]).to_numpy())
        if train.y_class.iloc[fit].nunique() != 2 or train.y_class.iloc[score].nunique() != 2:
            raise ValueError(
                f"Pli vide ou à classe unique, début {start.isoformat()}, "
                f"train={len(fit)}, évaluation={len(score)}"
            )
        folds.append((fit, score))
    return folds


def _search(name, pipe, x, y, folds, scoring, iterations, seed):
    space = SPACES[name]
    if not space:
        return pipe.fit(x, y), {}, None
    search = RandomizedSearchCV(
        estimator=pipe,
        param_distributions=space,
        n_iter=min(iterations, len(ParameterGrid(space))),
        scoring=scoring,
        cv=folds,
        random_state=seed,
        n_jobs=1,
        refit=True,
        error_score="raise",
    )
    search.fit(x, y)
    return search.best_estimator_, search.best_params_, float(search.best_score_)


def _fit_fixed_pair(train, valid, seed):
    """Rejouer les choix de juillet. Aucun accès aux données de test."""
    models = build_candidates(seed=seed)
    clf = models.classifiers["logistic"]
    reg = models.regressors["xgboost"]
    logistic = {k: v[0] for k, v in logistic_params(10.0).items()}
    logistic["model__class_weight"] = "balanced"
    quantile = {
        "model__objective": "reg:quantileerror",
        "model__quantile_alpha": 0.5,
        "model__n_estimators": 200,
        "model__max_depth": 4,
        "model__learning_rate": 0.05,
    }
    clf.set_params(prep=build_preprocessor(cyclic=True, include_month=False), **logistic)
    reg.set_params(**quantile)
    clf.fit(train.X, train.y_class)
    reg.fit(train.X, train.y_minutes)
    f1 = float(f1_score(valid.y_class, clf.predict(valid.X), zero_division=0))
    mae = float(mean_absolute_error(valid.y_minutes, reg.predict(valid.X)))
    if not np.isfinite([f1, mae]).all():
        raise ValueError("Score non fini")
    scores = [
        dict(
            task="classification",
            model="logistic",
            metric="f1",
            cv=None,
            params={**logistic, "cyclic": True, "include_month": False, "threshold": 0.5},
            validation=f1,
        ),
        dict(
            task="regression",
            model="xgboost",
            metric="mae_minutes",
            cv=None,
            params={**quantile, "cyclic": False},
            validation=mae,
        ),
    ]
    return Selection(clf, reg, "logistic", "xgboost", scores)


def tune_and_select(
    split: TemporalSplit,
    *,
    n_splits=3,
    iterations=4,
    include_xgboost=True,
    seed=SEED,
    simulated_lag_minutes=None,
    fixed_pair=False,
):
    """Les gagnants restent ajustés sur le train. Aucun accès au test final.

    Les références naïves participent à la comparaison, sans optimisation.
    En cas d'égalité, garder le premier modèle, en commençant par la référence.
    """
    if type(iterations) is not int or iterations < 1:
        raise ValueError("Nombre de configurations invalide")
    train, valid = split.train, split.validation
    _validate_train(train)
    _validate_train(valid)
    boundary = valid.metadata["decision_utc"].min()
    if not training_mask(
        train, cutoff_utc=boundary, simulated_lag_minutes=simulated_lag_minutes
    ).all():
        raise ValueError("Fuite temporelle entre entraînement et validation")
    if set(train.metadata["movement_id"]) & set(valid.metadata["movement_id"]):
        raise ValueError("Mouvement commun au train et à la validation")
    if set(train.metadata["feature_version"]) != set(valid.metadata["feature_version"]):
        raise ValueError("Versions Gold incompatibles")
    if fixed_pair:
        if not include_xgboost:
            raise ValueError("XGBoost requis pour le duo fixe")
        return _fit_fixed_pair(train, valid, seed)
    folds = temporal_folds(train, n_splits=n_splits, simulated_lag_minutes=simulated_lag_minutes)
    models = build_candidates(include_xgboost=include_xgboost, seed=seed)
    scores = []
    winners = {}
    for task, group in (("classification", models.classifiers), ("regression", models.regressors)):
        classification = task == "classification"
        target = train.y_class if classification else train.y_minutes
        scoring = (
            make_scorer(f1_score, pos_label=1, zero_division=0)
            if classification
            else "neg_mean_absolute_error"
        )
        best = -np.inf
        for name, pipe in group.items():
            fitted, params, cv = _search(
                name, pipe, train.X, target, folds, scoring, iterations, seed
            )
            predictions = fitted.predict(valid.X)
            value = float(
                f1_score(valid.y_class, predictions, zero_division=0)
                if classification
                else mean_absolute_error(valid.y_minutes, predictions)
            )
            if not np.isfinite(value) or (cv is not None and not np.isfinite(cv)):
                raise ValueError("Score non fini")
            scores.append(
                {
                    "task": task,
                    "model": name,
                    "params": params,
                    "metric": "f1" if classification else "mae_minutes",
                    "cv": cv if classification or cv is None else -cv,
                    "validation": value,
                }
            )
            rank = value if classification else -value
            if rank > best:
                best = rank
                winners[task] = (name, fitted)
    classifier_name, classifier = winners["classification"]
    regressor_name, regressor = winners["regression"]
    return Selection(classifier, regressor, classifier_name, regressor_name, scores)
