"""Contrôles communs aux tâches planifiées de collecte."""

import os
from datetime import datetime
from pathlib import Path


def interval_end(context) -> datetime:
    end = context.get("data_interval_end")
    if end is None:
        raise ValueError("Exécution sans intervalle daté")
    return end


def production_root(source: str) -> Path:
    """Utiliser la copie du dépôt qui partage le verrou et les journaux de cron."""
    if os.getenv("DST_ENV") != "production" or os.getenv("DST_PRODUCTION_ENABLED") != "1":
        raise RuntimeError(f"Exécution {source} non autorisée")
    if os.getenv("DST_CHECK_ONLY", "0") != "0":
        raise RuntimeError(f"Contrôle seul incompatible avec une exécution {source}")
    root = Path(os.getenv("DST_PROJECT_ROOT", ""))
    if not root.is_absolute():
        raise ValueError("Racine absolue du dépôt requise")
    return root
