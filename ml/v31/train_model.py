"""V3.1 retrospective validation only. Run with --train for fitting, --mlflow for local tracking."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

import joblib
from threadpoolctl import threadpool_limits

from ml.v3.extract import extract, FEATURES
from .search import prepare, select
from .diagnostics import diagnostics

ROOT = Path("/home/ubuntu/dst_data/ml/v31")
EXPERIMENT = "dst_cdg_v31_retrospective"


def track(archive, report):
    from mlflow.tracking import MlflowClient

    client = MlflowClient(tracking_uri="sqlite:///" + (ROOT / "tracking.db").as_posix())
    location = (ROOT / "mlruns").as_uri()
    exp = client.get_experiment_by_name(EXPERIMENT)
    if exp and exp.artifact_location.rstrip("/") != location:
        raise ValueError("Unexpected MLflow artifact location")
    eid = (
        exp.experiment_id
        if exp
        else client.create_experiment(EXPERIMENT, artifact_location=location)
    )
    uid = client.create_run(eid, tags={"mlflow.runName": archive.name}).info.run_id
    try:
        for param in ("mode", "version", "horizon_minutes", "validation_start", "test_start"):
            client.log_param(uid, param, report[param])
        for task, winner in report["winners"].items():
            client.log_param(uid, task, winner)
            for name, metrics in report["validation"][task].items():
                for key, value in metrics.items():
                    client.log_metric(uid, f"validation_{task}_{name}_{key}", float(value))
            for key, value in report["v3_reference"][task].items():
                client.log_metric(uid, f"reference_{task}_{key}", float(value))
        for key in ("threshold", "precision", "recall", "f1"):
            client.log_metric(
                uid, "validation_optimized_" + key, float(report["diagnostics"]["optimized"][key])
            )
        client.log_metric(uid, "duration_seconds", report["duration_seconds"])
        client.log_artifacts(uid, str(archive))
        client.set_terminated(uid, status="FINISHED")
    except Exception:
        client.set_terminated(uid, status="FAILED")
        raise
    return uid


def run(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--train", action="store_true")
    parser.add_argument("--mlflow", action="store_true")
    args = parser.parse_args(argv)
    if args.mlflow and not args.train:
        parser.error("--mlflow requires --train")
    train, validation, folds, report = prepare(extract())
    if not args.train:
        return dict(report, status="DIAGNOSTIC")
    tic = perf_counter()
    with threadpool_limits(limits=1):
        results, fitted = select(train, validation, folds)
        report.update(
            results,
            diagnostics=diagnostics(fitted, validation),
            inputs=list(FEATURES),
            used_features=list(FEATURES[:-1]),
            duration_seconds=perf_counter() - tic,
        )
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    archive = ROOT / (datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ_") + uuid4().hex)
    with TemporaryDirectory(dir=ROOT) as temp:
        stage = Path(temp) / "run"
        stage.mkdir(mode=0o700)
        (stage / "report.json").write_text(
            json.dumps(report, indent=2, allow_nan=False), encoding="utf-8"
        )
        for task, model in fitted.items():
            joblib.dump(model, stage / (task + ".joblib"), compress=3)
        stage.rename(archive)
    output = {k: v for k, v in report.items() if k != "cv"}
    output.update(status="VALIDATION", archive=str(archive))
    if args.mlflow:
        output["mlflow_run_id"] = track(archive, report)
    return output


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
