"""Contrôler le périmètre P1 avant le traitement global P2."""

import json

from pymongo import MongoClient

from infra.airflow.runners.gold_runner import settings
from pipelines.batch.gold.build_gold import build_gold, read_reference
from pipelines.batch.silver.export_reference import build_reference


def process():
    path, horizon, cutoff, write = settings()
    expected = read_reference(path)
    with MongoClient(
        "mongodb://127.0.0.1:27018/?directConnection=true",
        serverSelectionTimeoutMS=5000,
        tz_aware=True,
    ) as client:
        actual = build_reference(client["dst_silver_test"])
    if actual != expected:
        raise ValueError("Dates ou volumes différents du bilan P1. Vérifier la copie figée.")
    return build_gold(
        expected,
        horizon_minutes=horizon,
        history_cutoff_utc=cutoff,
        execute_test=write,
        simulated_lag_minutes=None,
    )


if __name__ == "__main__":
    print(json.dumps(process(), ensure_ascii=False, indent=2))
