"""Évaluation finale figée et importance par permutation sur validation."""

import numpy as np
from sklearn.inspection import permutation_importance
from sklearn.metrics import (
    confusion_matrix,
    f1_score,
    make_scorer,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    recall_score,
    roc_auc_score,
)

from pipelines.batch.gold.features import MODEL_COLUMNS

from .preprocessing import TemporalSplit
from .training import SEED
from .tuning import Selection


def _check(data):
    x = data.X
    if x.empty or tuple(x.columns) != MODEL_COLUMNS:
        raise ValueError("Variables ML absentes ou hors contrat")
    if not x.index.is_unique or any(
        not x.index.equals(obj.index) for obj in (data.y_class, data.y_minutes, data.metadata)
    ):
        raise ValueError("Index non alignés")
    if not x["direction"].isin(["arrival", "departure"]).all():
        raise ValueError("Direction inconnue")
    if not np.isfinite(data.y_minutes).all() or not data.y_class.isin([0, 1]).all():
        raise ValueError("Cibles invalides")
    if not data.y_class.eq(data.y_minutes.gt(15).astype(int)).all():
        raise ValueError("Classe incompatible avec le seuil de 15 minutes")


def _metrics(y, minutes, predicted, probability, estimates):
    if not len(y):
        return {"support": 0}
    positives = int(y.sum())
    predicted_positive = predicted.any()
    # Une classe absente rend l'AUC indéfinie. Conserver une matrice 2 x 2.
    return {
        "support": len(y),
        "positives": positives,
        "accuracy": float(np.mean(y == predicted)),
        "precision": float(precision_score(y, predicted, zero_division=0))
        if predicted_positive
        else None,
        "recall": float(recall_score(y, predicted, zero_division=0)) if positives else None,
        "f1": float(f1_score(y, predicted, zero_division=0))
        if positives or predicted_positive
        else None,
        "roc_auc": float(roc_auc_score(y, probability)) if 0 < positives < len(y) else None,
        "confusion_matrix": confusion_matrix(y, predicted, labels=[0, 1]).tolist(),
        "mae_minutes": float(mean_absolute_error(minutes, estimates)),
        "rmse_minutes": float(np.sqrt(mean_squared_error(minutes, estimates))),
        "bias_minutes": float(np.mean(estimates - minutes)),
    }


def _check_test_split(split):
    """Refuser tout chevauchement avec les données déjà utilisées."""
    test = split.test
    _check(test)
    meta = test.metadata
    ids = set(meta["movement_id"])
    if len(ids) != len(test.X) or meta["movement_id"].isna().any():
        raise ValueError("Identifiants de test invalides")
    if meta["feature_version"].nunique(dropna=False) != 1 or meta["feature_version"].isna().any():
        raise ValueError("Version Gold invalide")
    version = meta["feature_version"].iloc[0]
    if meta["decision_utc"].isna().any():
        raise ValueError("Décision de test absente")
    first_decision = meta["decision_utc"].min()
    for previous in (split.train.metadata, split.validation.metadata):
        if ids.intersection(previous["movement_id"]):
            raise ValueError("Mouvement du test déjà utilisé")
        if not previous["decision_utc"].lt(first_decision).all():
            raise ValueError("Chevauchement temporel")
        if not previous["feature_version"].eq(version).all():
            raise ValueError("Versions Gold incompatibles")

    return version, first_decision


def evaluate_final(selection: Selection, split: TemporalSplit):
    """Évaluer les gagnants sans ajustement, modification de seuil ni nouvelle sélection."""
    version, first_decision = _check_test_split(split)
    test = split.test
    classifier = selection.classifier
    classes = list(classifier.classes_)
    if sorted(classes) != [0, 1]:
        raise ValueError("Classes du modèle invalides")
    predicted = np.asarray(classifier.predict(test.X))
    probability = np.asarray(classifier.predict_proba(test.X))[:, classes.index(1)]
    estimates = np.asarray(selection.regressor.predict(test.X), dtype=float)
    if any(v.shape != (len(test.X),) for v in (predicted, probability, estimates)):
        raise ValueError("Dimensions de prédiction invalides")
    if not np.isin(predicted, [0, 1]).all() or not np.isfinite(estimates).all():
        raise ValueError("Prédictions invalides")
    if not ((probability >= 0) & (probability <= 1)).all():
        raise ValueError("Probabilités invalides")

    y = test.y_class.to_numpy(dtype=int)
    minutes = test.y_minutes.to_numpy(dtype=float)
    groups = {"overall": np.ones(len(y), dtype=bool)}
    for side in ("arrival", "departure"):
        groups[side] = test.X["direction"].eq(side).to_numpy(dtype=bool)
    return {
        "classifier": selection.classifier_name,
        "regressor": selection.regressor_name,
        "feature_version": version,
        "first_decision": first_decision.isoformat(),
        "last_decision": test.metadata["decision_utc"].max().isoformat(),
        "metrics": {
            name: _metrics(
                y[mask], minutes[mask], predicted[mask], probability[mask], estimates[mask]
            )
            for name, mask in groups.items()
        },
    }


def explain_validation(selection: Selection, split: TemporalSplit, *, repeats=5, seed=SEED):
    """Importance descriptive sur les colonnes d'origine. Ne mesure pas un effet causal."""
    valid = split.validation
    _check(valid)
    if type(repeats) is not int or repeats < 1:
        raise ValueError("Nombre de répétitions invalide")
    results = {}
    tasks = (
        ("f1_drop", selection.classifier, valid.y_class, make_scorer(f1_score, zero_division=0)),
        ("mae_increase_minutes", selection.regressor, valid.y_minutes, "neg_mean_absolute_error"),
    )
    for metric, model, target, scoring in tasks:
        scores = permutation_importance(
            model, valid.X, target, scoring=scoring, n_repeats=repeats, random_state=seed, n_jobs=1
        )
        records = [
            {"feature": col, "mean": float(mean), "std": float(std)}
            for col, mean, std in zip(
                valid.X.columns, scores.importances_mean, scores.importances_std, strict=True
            )
        ]
        results[metric] = sorted(records, key=lambda row: row["mean"], reverse=True)
    return results
