"""Le worker Airflow ne charge ni PyMongo ni psycopg2."""

import logging
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path


def settings():
    mode = os.getenv("DST_GOLD_MODE")
    if mode not in ("validate-test", "execute-test") or os.getenv("DST_ENV") != "test":
        raise ValueError("Mode Gold de test explicite requis")
    if os.getenv("DST_PRODUCTION_ENABLED", "0") != "0":
        raise ValueError("Production interdite")
    path = Path(os.getenv("DST_SILVER_REFERENCE", ""))
    if not path.is_absolute() or path.suffix != ".json" or path.is_symlink() or not path.is_file():
        raise ValueError("Bilan P1 local requis")
    raw = os.getenv("DST_GOLD_HORIZON_MINUTES", "")
    if not raw.isascii() or not raw.isdecimal():
        raise ValueError("Horizon entier explicite requis")
    cutoff = None
    if "DST_GOLD_HISTORY_CUTOFF" in os.environ:
        cutoff = datetime.fromisoformat(os.environ["DST_GOLD_HISTORY_CUTOFF"])
        if cutoff.utcoffset() is None:
            raise ValueError("Coupure sans fuseau horaire")
        cutoff = cutoff.astimezone(UTC)
    write = mode == "execute-test"
    if write:
        port = os.getenv("DST_GOLD_TEST_PORT", "")
        if not port.isascii() or not port.isdecimal() or not 1 <= int(port) <= 65535:
            raise ValueError("Port PostgreSQL de test explicite requis")
    return path, int(raw), cutoff, write


def run() -> None:
    if os.getenv("DST_GOLD_MODE", "simulate") == "simulate":
        logging.getLogger(__name__).info(
            "SIMULATION Gold | bilan P1, Silver 2026, indicateurs, qualité | aucun accès"
        )
        return
    root = Path(os.getenv("DST_PROJECT_ROOT", ""))
    if not root.is_absolute():
        raise ValueError("Racine absolue requise")
    _, _, _, write = settings()
    keys = [
        "HOME", "PATH", "DST_ENV", "DST_GOLD_MODE", "DST_SILVER_REFERENCE",
        "DST_GOLD_HORIZON_MINUTES", "DST_GOLD_HISTORY_CUTOFF",
    ]
    if write:
        keys.extend(["DST_GOLD_TEST_PORT", "PGUSER", "PGPASSFILE"])
    subprocess.run(
        [str(root / ".venv/bin/python"), "-B", "-m", "infra.airflow.gold_job"],
        cwd=root,
        check=True,
        env={key: os.environ[key] for key in keys if key in os.environ},
    )
