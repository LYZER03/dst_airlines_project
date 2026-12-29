"""Chargement différé des deux pipelines P3 depuis une archive locale de confiance.

DST_ML_V2_ARCHIVE désigne un dossier absolu choisi par l'exploitant. Ne jamais
accepter un chemin HTTP ou un fichier transmis par un client. La désérialisation
Joblib peut exécuter du code. Les contrôles de format ne prouvent pas la provenance.
"""

import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from importlib.metadata import version
from pathlib import Path

import joblib
from fastapi import HTTPException
from sklearn.pipeline import Pipeline
from sklearn.utils.validation import check_is_fitted

from pipelines.batch.gold.features import MODEL_COLUMNS
from shared.api_v2 import ModelInfo
from shared.replay_policy import history_allowed, simulation_enabled

LOG = logging.getLogger(__name__)
CLASSIFIERS = {
    "dummy": "DummyClassifier",
    "logistic": "LogisticRegression",
    "random_forest": "RandomForestClassifier",
    "xgboost": "XGBClassifier",
}
REGRESSORS = {
    "dummy": "DummyRegressor",
    "ridge": "Ridge",
    "random_forest": "RandomForestRegressor",
    "xgboost": "XGBRegressor",
}


@dataclass(frozen=True)
class Models:
    info: ModelInfo
    classifier: Pipeline
    regressor: Pipeline


def _file(root, name):
    path = root / name
    if path.is_symlink() or not path.is_file() or path.resolve().parent != root:
        raise ValueError("Fichier local absent ou hors archive")
    return path


def _info(root):
    meta = json.loads(_file(root, "metadata.json").read_text(encoding="utf-8"))
    report = json.loads(_file(root, "evaluation.json").read_text(encoding="utf-8"))
    config = report["configuration"]
    info = ModelInfo(
        classifier=meta["classifier"],
        regressor=meta["regressor"],
        feature_version=meta["feature_version"],
        history_mode=meta["history_mode"],
        horizon_minutes=config["horizon_minutes"],
    )
    if not history_allowed(info.feature_version, info.horizon_minutes, info.history_mode):
        raise ValueError("Historique simulé réservé aux expériences")
    lag = config["simulated_lag_minutes"]
    if info.history_mode == "simulated":
        if type(lag) is not int or lag != 60:
            raise ValueError("Latence simulée incompatible")
    elif lag is not None:
        raise ValueError("Latence interdite en mode strict")
    prefix = f"2026.1-h{info.horizon_minutes}-"
    if not info.feature_version.startswith(prefix):
        raise ValueError("Version ou horizon incohérent")
    mode = info.feature_version[len(prefix):]
    if info.history_mode == "strict" and mode != "rolling" and datetime.fromisoformat(mode).utcoffset() is None:
        raise ValueError("Coupure sans fuseau")
    if meta["source"] != "dst_gold.gold_ml_features_v2 + dst_gold.gold_movements":
        raise ValueError("Source Gold incompatible")
    if meta["target"] != "delay_minutes > 15" or meta["features"] != list(MODEL_COLUMNS):
        raise ValueError("Contrat ML incompatible")
    if any(meta[key] != report[key] for key in ("classifier", "regressor", "feature_version")):
        raise ValueError("Rapport et métadonnées incompatibles")
    if info.classifier not in CLASSIFIERS or info.regressor not in REGRESSORS:
        raise ValueError("Famille de modèle inconnue")
    if meta["versions"]["scikit-learn"] != version("scikit-learn"):
        raise ValueError("Version scikit-learn différente de celle de l'entraînement")
    return info


def _pipeline(path, expected):
    pipeline = joblib.load(path)
    if not isinstance(pipeline, Pipeline) or list(pipeline.named_steps) != ["prep", "model"]:
        raise ValueError("Pipeline P3 attendu")
    if type(pipeline.named_steps["model"]).__name__ != expected:
        raise ValueError("Modèle différent du gagnant déclaré")
    check_is_fitted(pipeline)
    if tuple(pipeline.feature_names_in_) != MODEL_COLUMNS:
        raise ValueError("Prédicteurs incompatibles")
    return pipeline


@lru_cache(maxsize=1)
def _load(archive: str, simulation_permitted: bool) -> Models:
    path = Path(archive)
    if not path.is_absolute() or path.drive.startswith("\\\\") or path.is_symlink():
        raise ValueError("Chemin local absolu requis")
    root = path.resolve(strict=True)
    info = _info(root)
    if info.history_mode == "simulated" and not simulation_permitted:
        raise ValueError("Archive expérimentale interdite")
    classifier_path = _file(root, "classifier.joblib")
    regressor_path = _file(root, "regressor.joblib")
    clf = _pipeline(classifier_path, CLASSIFIERS[info.classifier])
    if list(clf.classes_) != [0, 1] or not callable(getattr(clf, "predict_proba", None)):
        raise ValueError("Classification binaire incompatible")
    reg = _pipeline(regressor_path, REGRESSORS[info.regressor])
    return Models(info, clf, reg)


def get_models() -> Models:
    """Dépendance FastAPI V2. Aucun chargement à l'import ni repli vers la V1."""
    archive = os.environ.get("DST_ML_V2_ARCHIVE")
    if archive:
        try:
            # Une autorisation retirée doit aussi invalider un résultat en cache.
            return _load(archive, simulation_enabled())
        except Exception as error:
            LOG.warning("Archive ML V2 indisponible (%s)", type(error).__name__)
    raise HTTPException(status_code=503, detail="Modèles ML V2 indisponibles")
