"""Autorisation locale du rejeu expérimental P7, fermée par défaut."""

import os

SIMULATED_VERSION = "2026.1-h60-rolling-simlag60"


def simulation_enabled() -> bool:
    return (
        os.getenv("DST_ENV") == "test"
        and os.getenv("DST_PRODUCTION_ENABLED") == "0"
        and os.getenv("DST_STREAMING_ALLOW_SIMULATED") == "1"
    )


def history_allowed(version: str, horizon: int, mode: str) -> bool:
    """Vérifier le mode déclaré en plus du contrôle de format de la version."""
    if version == SIMULATED_VERSION:
        return mode == "simulated" and horizon == 60 and simulation_enabled()
    return mode == "strict" and "-simlag" not in version
