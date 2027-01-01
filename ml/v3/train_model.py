"""V3 benchmark CLI. No training without --train, no December scores without --final."""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import joblib
from threadpoolctl import threadpool_limits

from .extract import FEATURES, extract, split
from .training import compare, evaluate

ROOT = Path("/home/ubuntu/dst_data/ml/v3")
EXPERIMENT = "dst_cdg_v3_retrospective"


def track(root, archive, report):
    from mlflow.tracking import MlflowClient

    client = MlflowClient(tracking_uri="sqlite:///" + (root / "tracking.db").as_posix())
    location = (root / "mlruns").as_uri()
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
        for key in ("version", "mode", "validation_start", "test_start", "horizon_minutes"):
            client.log_param(uid, key, report[key])
        for task, winner in report["winners"].items():
            client.log_param(uid, task, winner)
            for name, metrics in report["validation"][task].items():
                for key, value in metrics.items():
                    client.log_metric(uid, f"validation_{task}_{name}_{key}", float(value))
            for key, value in report.get("test", {}).get(task, {}).items():
                client.log_metric(uid, f"test_{task}_{key}", float(value))
        client.log_artifacts(uid, str(archive))
        client.set_terminated(uid, status="FINISHED")
    except Exception:
        client.set_terminated(uid, status="FAILED")
        raise
    return uid


def run(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--train", action="store_true")
    parser.add_argument("--final", action="store_true")
    parser.add_argument("--mlflow", action="store_true")
    args = parser.parse_args(argv)
    if (args.final or args.mlflow) and not args.train:
        parser.error("--train required")
    parts, report = split(extract())
    if not args.train:
        return dict(report, status="DIAGNOSTIC")
    results, winners, fitted = compare(parts["train"], parts["validation"])
    report.update(validation=results, winners=winners, inputs=list(FEATURES))
    if args.final:
        with threadpool_limits(limits=1):
            report["test"] = {
                task: evaluate(task, model, parts["test"]) for task, model in fitted.items()
            }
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
    report["archive"] = str(archive)
    if args.mlflow:
        report["mlflow_run_id"] = track(ROOT, archive, report)
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
