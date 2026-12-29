"""Lancer le pipeline ML existant dans le venv métier local."""

import logging
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path


def _number(key: str, minimum: int, default: str = "") -> str:
    value = os.getenv(key, default)
    if not value.isascii() or not value.isdecimal() or int(value) < minimum:
        raise ValueError(f"{key} invalide")
    return str(int(value))


def _instant(key: str) -> datetime:
    value = datetime.fromisoformat(os.getenv(key, ""))
    if value.utcoffset() is None:
        raise ValueError(f"{key} sans fuseau horaire")
    return value.astimezone(UTC)


def run(run_id: str, try_number: int) -> None:
    mode = os.getenv("DST_ML_MODE", "simulate")
    if mode == "simulate":
        logging.getLogger(__name__).info(
            "SIMULATION ML | aucun accès à Gold, aucun entraînement, aucune archive"
        )
        return
    if mode not in ("diagnose", "train", "final") or os.getenv("DST_ENV") != "test":
        raise ValueError("Mode ML de test explicite requis")
    if os.getenv("DST_PRODUCTION_ENABLED", "0") != "0":
        raise ValueError("Production interdite")
    root = Path(os.getenv("DST_PROJECT_ROOT", ""))
    if not root.is_absolute():
        raise ValueError("Racine absolue requise")
    root = root.resolve()
    port = _number("DST_GOLD_TEST_PORT", 1)
    if int(port) > 65535:
        raise ValueError("Port de test invalide")
    validation = _instant("DST_ML_VALIDATION_START")
    test = _instant("DST_ML_TEST_START")
    if validation >= test:
        raise ValueError("La validation doit précéder le test")

    args = [
        str(root / ".venv/bin/python"), "-B", "-m", "ml.v2.train_model",
        "--horizon-minutes", _number("DST_GOLD_HORIZON_MINUTES", 0),
        "--validation-start", validation.isoformat(),
        "--test-start", test.isoformat(),
        "--folds", _number("DST_ML_FOLDS", 2, "3"),
        "--iterations", _number("DST_ML_ITERATIONS", 1, "4"),
        "--diagnose" if mode == "diagnose" else "--train",
    ]
    xgb = os.getenv("DST_ML_XGBOOST", "1")
    if xgb not in ("0", "1"):
        raise ValueError("DST_ML_XGBOOST doit valoir 0 ou 1")
    fixed = os.getenv("DST_ML_FIXED_PAIR", "0")
    if fixed not in ("0", "1"):
        raise ValueError("DST_ML_FIXED_PAIR doit valoir 0 ou 1")
    if fixed == "1":
        if xgb == "0":
            raise ValueError("DST_ML_FIXED_PAIR exige XGBoost")
        args.append("--fixed-pair")
    if xgb == "0":
        args.append("--without-xgboost")

    if mode == "final":
        if not run_id or os.getenv("DST_ML_FINAL_RUN_ID") != run_id or try_number != 1:
            raise ValueError("Évaluation finale non confirmée pour cette exécution")
        output = Path(os.getenv("DST_ML_OUTPUT_DIR", ""))
        if not output.is_absolute() or output.is_symlink():
            raise ValueError("Dossier ML absolu requis")
        output = output.resolve()
        if output.is_relative_to(root) or any(
            (folder / ".git").exists() for folder in (output, *output.parents)
        ):
            raise ValueError("Dossier ML hors Git requis")
        args.extend(["--final", "--output-dir", str(output), "--mlflow"])

    env = {k: os.environ[k] for k in ("HOME", "PATH", "PGUSER", "PGPASSFILE") if k in os.environ}
    env.update(DST_GOLD_TEST_PORT=port, PYTHON_DOTENV_DISABLED="1")
    subprocess.run(args, cwd=root, env=env, check=True)
