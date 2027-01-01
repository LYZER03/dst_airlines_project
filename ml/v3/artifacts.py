"""Archivage local et suivi MLflow communs aux expériences V3 et V3.1."""

import json
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import joblib


def save_archive(root, report, fitted):
    """Publier le dossier seulement quand le rapport et tous les modèles sont prêts."""
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    archive = root / (datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ_") + uuid4().hex)
    with TemporaryDirectory(dir=root) as temp:
        stage = Path(temp) / "run"
        stage.mkdir(mode=0o700)
        (stage / "report.json").write_text(
            json.dumps(report, indent=2, allow_nan=False), encoding="utf-8"
        )
        for task, model in fitted.items():
            joblib.dump(model, stage / (task + ".joblib"), compress=3)
        stage.rename(archive)
    return archive


@contextmanager
def tracked_run(root, experiment, archive, report):
    """Journaliser la validation, puis laisser chaque version ajouter ses mesures."""
    from mlflow.tracking import MlflowClient

    client = MlflowClient(tracking_uri="sqlite:///" + (root / "tracking.db").as_posix())
    location = (root / "mlruns").as_uri()
    exp = client.get_experiment_by_name(experiment)
    if exp and exp.artifact_location.rstrip("/") != location:
        raise ValueError("Unexpected MLflow artifact location")
    eid = (
        exp.experiment_id
        if exp
        else client.create_experiment(experiment, artifact_location=location)
    )
    uid = client.create_run(eid, tags={"mlflow.runName": archive.name}).info.run_id
    try:
        for key in ("version", "mode", "validation_start", "test_start", "horizon_minutes"):
            client.log_param(uid, key, report[key])
        for task, winner in report["winners"].items():
            client.log_param(uid, task, winner)
            for name, metrics in report["validation"][task].items():
                for key, value in metrics.items():
                    client.log_metric(uid, f"validation_{task}_{name}_{key}", float(value))
        yield client, uid
        client.log_artifacts(uid, str(archive))
        client.set_terminated(uid, status="FINISHED")
    except Exception:
        client.set_terminated(uid, status="FAILED")
        raise
