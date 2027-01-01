"""V3.1 retrospective validation only. Run with --train for fitting, --mlflow for local tracking."""

import argparse
import json
from pathlib import Path
from time import perf_counter

from threadpoolctl import threadpool_limits

from ml.v3.artifacts import save_archive, tracked_run
from ml.v3.extract import extract, FEATURES
from .search import prepare, select
from .diagnostics import diagnostics

ROOT = Path("/home/ubuntu/dst_data/ml/v31")
EXPERIMENT = "dst_cdg_v31_retrospective"


def track(archive, report):
    with tracked_run(ROOT, EXPERIMENT, archive, report) as (client, uid):
        for task in report["winners"]:
            for key, value in report["v3_reference"][task].items():
                client.log_metric(uid, f"reference_{task}_{key}", float(value))
        for key in ("threshold", "precision", "recall", "f1"):
            client.log_metric(
                uid, "validation_optimized_" + key, float(report["diagnostics"]["optimized"][key])
            )
        client.log_metric(uid, "duration_seconds", report["duration_seconds"])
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
    archive = save_archive(ROOT, report, fitted)
    output = {k: v for k, v in report.items() if k != "cv"}
    output.update(status="VALIDATION", archive=str(archive))
    if args.mlflow:
        output["mlflow_run_id"] = track(archive, report)
    return output


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
