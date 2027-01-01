"""V3 benchmark CLI. No training without --train, no December scores without --final."""

import argparse
import json
from pathlib import Path

from threadpoolctl import threadpool_limits

from .artifacts import save_archive, tracked_run
from .extract import FEATURES, extract, split
from .training import compare, evaluate

ROOT = Path("/home/ubuntu/dst_data/ml/v3")
EXPERIMENT = "dst_cdg_v3_retrospective"


def track(root, archive, report):
    with tracked_run(root, EXPERIMENT, archive, report) as (client, uid):
        for task in report["winners"]:
            for key, value in report.get("test", {}).get(task, {}).items():
                client.log_metric(uid, f"test_{task}_{key}", float(value))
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
    archive = save_archive(ROOT, report, fitted)
    report["archive"] = str(archive)
    if args.mlflow:
        report["mlflow_run_id"] = track(ROOT, archive, report)
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
