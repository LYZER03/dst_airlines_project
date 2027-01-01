"""Aucun accès au réseau ou aux archives en simulation."""

import logging
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path


def run(end: datetime) -> None:
    if end.utcoffset() is None or end < datetime(2026, 12, 28, 10, tzinfo=UTC):
        raise ValueError("Créneau UTC invalide")
    day = end.astimezone(UTC).date().isoformat()
    mode = os.getenv("DST_OPENSKY_AUDIT_MODE", "simulate")
    if mode == "simulate":
        logging.getLogger(__name__).info("SIMULATION LFPG | dates AF-KLM avant %s | sans accès", day)
        return
    if mode != "audit":
        raise ValueError("Mode inconnu")
    root = Path(os.getenv("DST_PROJECT_ROOT", ""))
    if not root.is_absolute():
        raise ValueError("Racine absolue requise")
    subprocess.run(
        [str(root / ".venv/bin/python"), "-B", "-m", "infra.airflow.opensky_audit", day],
        cwd=root,
        check=True,
        env={key: os.environ[key] for key in ("HOME", "PATH") if key in os.environ},
    )
