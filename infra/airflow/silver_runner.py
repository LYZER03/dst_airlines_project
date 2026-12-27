"""Séparer le venv Airflow du venv métier et exclure la production."""

import logging
import os
import subprocess
from pathlib import Path


def run() -> None:
    mode = os.getenv("DST_SILVER_MODE", "simulate")
    if mode == "simulate":
        logging.getLogger(__name__).info(
            "SIMULATION Silver 2026 | Bronze → préparation → contrôles → bilan P1 | aucun accès"
        )
        return
    if mode != "execute-test" or os.getenv("DST_ENV") != "test":
        raise ValueError("Mode Silver de test explicite requis")
    if os.getenv("DST_PRODUCTION_ENABLED", "0") != "0":
        raise ValueError("Environnement de production interdit")
    root = Path(os.getenv("DST_PROJECT_ROOT", ""))
    output = Path(os.getenv("DST_SILVER_REFERENCE", ""))
    if not root.is_absolute() or not output.is_absolute() or output.suffix != ".json":
        raise ValueError("Racine et destination JSON absolues requises")
    subprocess.run(
        [str(root / ".venv/bin/python"), "-B", "-m", "infra.airflow.silver_job", str(output)],
        check=True,
        cwd=root,
        env={key: os.environ[key] for key in ("HOME", "PATH", "DST_ENV", "DST_SILVER_MODE") if key in os.environ},
    )
