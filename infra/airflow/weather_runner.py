"""Préparer la relève du cron météo sans importer les clients métier."""

import logging
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

LOG = logging.getLogger(__name__)
START = datetime(2026, 12, 28, 4, tzinfo=UTC)


def command(interval_end: datetime) -> list[str]:
    if interval_end.utcoffset() is None:
        raise ValueError("Fuseau horaire obligatoire")
    if interval_end.astimezone(UTC) < START:
        raise ValueError("Créneau antérieur au démarrage")
    # run.sh accepte uniquement --execute pour la météo en exécution réelle.
    # Il fixe les bases et la limite. Le plan dépend des horaires présents.
    return ["bash", "scripts/automation/daily_weather.sh", "--execute"]


def run(interval_end: datetime) -> None:
    args = command(interval_end)
    mode = os.environ.get("DST_WEATHER_MODE", "simulate")
    if mode == "simulate":
        LOG.info(
            "SIMULATION météo UTC %s | commande non exécutée | %s",
            interval_end.astimezone(UTC).isoformat(),
            " ".join(args),
        )
        return
    if mode != "execute":
        raise ValueError("Mode météo inconnu")
    if os.environ.get("DST_ENV") != "production" or os.environ.get("DST_PRODUCTION_ENABLED") != "1":
        raise RuntimeError("Exécution météo non autorisée")
    if os.environ.get("DST_CHECK_ONLY", "0") != "0":
        raise RuntimeError("Contrôle seul incompatible avec une exécution météo")
    root = Path(os.environ.get("DST_PROJECT_ROOT", ""))
    if not root.is_absolute():
        raise ValueError("Racine absolue du dépôt requise")
    result = subprocess.run(args, cwd=root, check=False)
    if result.returncode == 75:
        raise RuntimeError("Verrou partagé indisponible. Vérifier les journaux avant relance.")
    result.check_returncode()
