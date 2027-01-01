"""Archives locales ML 2026 et suivi MLflow facultatif. Aucun déploiement."""

import json
import platform
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import joblib
import numpy as np

from pipelines.batch.gold.features import MODEL_COLUMNS

from .preprocessing import TemporalSplit
from .tuning import Selection

EXPERIMENT = "dst_airlines_cdg_2026"
SOURCE = "dst_gold.gold_ml_features_v2 + dst_gold.gold_movements"


def _scalar(value):
    if isinstance(value, np.generic):
        return value.item()
    raise TypeError(f"Valeur non sérialisable : {type(value).__name__}")


def _json(data):
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False, default=_scalar)


def _versions():
    result = {"python": platform.python_version()}
    for package in (
        "scikit-learn",
        "pandas",
        "numpy",
        "joblib",
        "xgboost",
        "xgboost-cpu",
        "mlflow",
    ):
        try:
            result.setdefault(package.removesuffix("-cpu"), version(package))
        except PackageNotFoundError:
            continue
    return result


def _winning_params(selection):
    params = {}
    for task, name, pipeline in (
        ("classification", selection.classifier_name, selection.classifier),
        ("regression", selection.regressor_name, selection.regressor),
    ):
        # Conserver aussi les réglages fixes et la stratégie des modèles naïfs.
        if hasattr(pipeline, "named_steps"):
            model = pipeline.named_steps["model"]
            for key, value in model.get_params(deep=False).items():
                if isinstance(value, (str, bool, int)) or (
                    isinstance(value, float) and np.isfinite(value)
                ):
                    params[f"{task}.{key}"] = value
        for score in selection.scores:
            if score["task"] != task or score["model"] != name:
                continue
            for key, value in score["params"].items():
                key = key.removeprefix("model__")
                params[f"{task}.{key}"] = "None" if value is None else value
    return params


def _metadata(selection, split, evaluation):
    if (
        selection.classifier_name != evaluation["classifier"]
        or selection.regressor_name != evaluation["regressor"]
    ):
        raise ValueError("Sélection différente des modèles évalués")
    periods = {}
    for name in ("train", "validation", "test"):
        data = getattr(split, name)
        meta = data.metadata
        if tuple(data.X.columns) != MODEL_COLUMNS or meta.empty:
            raise ValueError("Jeu ML vide ou colonnes incompatibles")
        if not meta["feature_version"].eq(evaluation["feature_version"]).all():
            raise ValueError("Version Gold différente du rapport")
        periods[name] = {
            "size": len(meta),
            "first": meta["decision_utc"].min().isoformat(),
            "last": meta["decision_utc"].max().isoformat(),
        }
    test = periods["test"]
    if (
        test["size"] != evaluation["metrics"]["overall"]["support"]
        or test["first"] != evaluation["first_decision"]
        or test["last"] != evaluation["last_decision"]
    ):
        raise ValueError("Période de test différente du rapport")
    return {
        "source": SOURCE,
        "feature_version": evaluation["feature_version"],
        "history_mode": "simulated" if "-simlag" in evaluation["feature_version"] else "strict",
        "target": "delay_minutes > 15",
        "features": list(MODEL_COLUMNS),
        "classifier": selection.classifier_name,
        "regressor": selection.regressor_name,
        "periods": periods,
        "excluded_train": split.excluded_train,
        "excluded_validation": split.excluded_validation,
        "versions": _versions(),
        "winning_params": _winning_params(selection),
    }


def _client(root):
    from mlflow.tracking import MlflowClient

    return MlflowClient(tracking_uri="sqlite:///" + (root / "tracking.db").as_posix())


def _track(root, archive, metadata, evaluation):
    """Enregistrer les paramètres retenus, les scores numériques et les fichiers du test."""
    client = _client(root)
    location = (root / "mlruns").as_uri()
    experiment = client.get_experiment_by_name(EXPERIMENT)
    if experiment is None:
        experiment_id = client.create_experiment(EXPERIMENT, artifact_location=location)
    else:
        if experiment.artifact_location.rstrip("/") != location:
            raise ValueError("Emplacement MLflow différent du dossier local")
        experiment_id = experiment.experiment_id
    run = client.create_run(experiment_id, tags={"mlflow.runName": archive.name})
    run_id = run.info.run_id
    try:
        for key in ("source", "feature_version", "history_mode", "classifier", "regressor"):
            client.log_param(run_id, key, metadata[key])
        for key, value in metadata["winning_params"].items():
            client.log_param(run_id, key, str(value))
        for name, period in metadata["periods"].items():
            for field, value in period.items():
                client.log_param(run_id, f"{name}_{field}", value)
        for group, metrics in evaluation["metrics"].items():
            for key, value in metrics.items():
                if isinstance(value, (int, float)):
                    client.log_metric(run_id, f"{group}_{key}", float(value))
        client.log_artifacts(run_id, str(archive))
        client.set_terminated(run_id, status="FINISHED")
    except Exception:
        client.set_terminated(run_id, status="FAILED")
        raise
    return run_id


def save_run(
    selection: Selection,
    split: TemporalSplit,
    evaluation,
    importance,
    *,
    output_dir,
    tracking=False,
):
    """Sauvegarder les pipelines complets et les rapports dans un nouveau dossier.

    Indiquer un dossier de travail hors Git. Les fichiers joblib doivent rester
    de provenance fiable. Un échec MLflow conserve l'archive et remonte une erreur.
    """
    if type(tracking) is not bool:
        raise ValueError("Activation MLflow explicite requise")
    metadata = _metadata(selection, split, evaluation)
    now = datetime.now(UTC)
    metadata["created_utc"] = now.isoformat()
    reports = {
        "metadata.json": _json(metadata),
        "evaluation.json": _json(evaluation),
        "validation_scores.json": _json(selection.scores),
        "importance.json": _json(importance),
    }
    root = Path(output_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    archive = root / (now.strftime("%Y%m%dT%H%M%SZ_") + uuid4().hex)
    with TemporaryDirectory(dir=root) as temp:
        staging = Path(temp) / "run"
        staging.mkdir()
        for filename, content in reports.items():
            (staging / filename).write_text(content + "\n", encoding="utf-8")
        joblib.dump(selection.classifier, staging / "classifier.joblib", compress=3)
        joblib.dump(selection.regressor, staging / "regressor.joblib", compress=3)
        staging.rename(archive)
    run_id = None
    if tracking:
        try:
            run_id = _track(root, archive, metadata, evaluation)
        except Exception as exc:
            raise RuntimeError(f"Échec MLflow. Archive locale conservée dans {archive}") from exc
    return {"archive": str(archive), "mlflow_run_id": run_id}
