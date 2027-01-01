"""Plan AF-KLM sans importer Airflow ni les clients des fournisseurs."""

import os
import subprocess
from datetime import UTC, date, datetime, timedelta

from infra.airflow.runners.collection import production_root

START = date(2026, 12, 24)


def command(job: str, interval_end: datetime) -> list[str]:
    if interval_end.utcoffset() is None:
        raise ValueError("Fuseau horaire obligatoire")
    day = interval_end.astimezone(UTC).date()
    if day < START:
        raise ValueError("Date antérieure au démarrage")
    if job == "daily":
        return ["ingestion_bronze", "--date", (day - timedelta(days=1)).isoformat()]
    if job == "backfill":
        return [
            "backfill",
            "--start-date",
            "2026-06-25",
            "--end-date",
            (day - timedelta(days=2)).isoformat(),
            "--limit",
            "8",
            "--execute",
        ]
    raise ValueError("Traitement inconnu")


def run(job: str, interval_end: datetime) -> None:
    args = command(job, interval_end)
    mode = os.environ.get(f"DST_AFKLM_{job.upper()}_MODE", "simulate")
    if mode == "simulate":
        print("SIMULATION uniquement, aucune exécution", *args)
        return
    if mode != "execute":
        raise ValueError("Mode inconnu")
    root = production_root("AF-KLM")
    result = subprocess.run(["bash", "scripts/automation/run.sh", *args], check=False, cwd=root)
    if result.returncode == 75:
        raise RuntimeError("Code 75, quota ou verrou indisponible. Vérifier les logs AF-KLM.")
    result.check_returncode()
