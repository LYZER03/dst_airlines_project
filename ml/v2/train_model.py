"""Pipeline ML CDG 2026. Par défaut, vérifier le plan hors ligne.

Lancement par python -m ml.v2.train_model. Utiliser une base dst_gold_test validée
et le port local DST_GOLD_TEST_PORT. Réserver --final à une évaluation figée.
"""

import argparse
import json
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import psycopg2

from pipelines.batch.gold.build_gold import _connect_test

from .artifacts import save_run
from .diagnostics import diagnose
from .eda import explore
from .evaluation import evaluate_final, explain_validation
from .extract import extract_dataset
from .preprocessing import split_dataset
from .training import SEED
from .tuning import tune_and_select


def _instant(value):
    dt = datetime.fromisoformat(value)
    if dt.utcoffset() is None:
        raise argparse.ArgumentTypeError("Fuseau horaire obligatoire")
    return dt.astimezone(UTC)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--horizon-minutes", required=True, type=int)
    parser.add_argument("--validation-start", required=True, type=_instant)
    parser.add_argument("--test-start", required=True, type=_instant)
    parser.add_argument("--simulated-lag-minutes", type=int)
    parser.add_argument("--folds", type=int, default=3)
    parser.add_argument("--iterations", type=int, default=4)
    parser.add_argument("--without-xgboost", action="store_true")
    parser.add_argument(
        "--fixed-pair",
        action="store_true",
        help="Logistique cyclique et XGBoost médian, sans recherche",
    )
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--diagnose", action="store_true", help="Lire Gold sans entraînement")
    actions.add_argument("--train", action="store_true", help="Lire Gold et ajuster sur train")
    parser.add_argument("--final", action="store_true", help="Évaluer sur test et sauvegarder")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--mlflow", action="store_true", help="Suivi local de l'évaluation finale")
    args = parser.parse_args(argv)
    if args.fixed_pair and args.without_xgboost:
        parser.error("--fixed-pair exige XGBoost")
    if args.validation_start >= args.test_start:
        parser.error("La validation doit précéder le test")
    if args.horizon_minutes < 0 or args.folds < 2 or args.iterations < 1:
        parser.error("Horizon, nombre de plis ou budget invalide")
    if args.simulated_lag_minutes is not None and args.simulated_lag_minutes < 0:
        parser.error("Délai simulé négatif")
    if args.final and (not args.train or args.output_dir is None):
        parser.error("--final exige --train et --output-dir")
    if not args.final and (args.mlflow or args.output_dir is not None):
        parser.error("Sauvegarde et MLflow réservés à --final")
    return args


def run(argv=None):
    args = parse_args(argv)
    lag = args.simulated_lag_minutes
    plan = {
        "horizon_minutes": args.horizon_minutes,
        "validation_start": args.validation_start.isoformat(),
        "test_start": args.test_start.isoformat(),
        "simulated_lag_minutes": lag,
        "folds": args.folds,
        "iterations": 0 if args.fixed_pair else args.iterations,
        "fixed_pair": args.fixed_pair,
        "include_xgboost": not args.without_xgboost,
        "seed": SEED,
    }
    if not (args.train or args.diagnose):
        return {"mode": "plan", "configuration": plan}

    with closing(_connect_test()) as connection:
        data = extract_dataset(
            connection,
            horizon_minutes=args.horizon_minutes,
            allow_simulated_history=lag is not None,
        )
    checks = diagnose(
        data,
        validation_start=args.validation_start,
        test_start=args.test_start,
        n_splits=args.folds,
        simulated_lag_minutes=lag,
    )
    if args.diagnose:
        return {"mode": "diagnostic", "configuration": plan, "checks": checks}
    if not checks["ready"]:
        raise ValueError("Diagnostic bloquant : " + json.dumps(checks, ensure_ascii=False))
    split = split_dataset(
        data,
        validation_start=args.validation_start,
        test_start=args.test_start,
        simulated_lag_minutes=lag,
    )
    eda = explore(data, cutoff_utc=args.validation_start, simulated_lag_minutes=lag)
    # P3.6 construit et ajuste les candidats de P3.5 dans chaque pli.
    # Ne pas appeler fit_candidates séparément.
    selection = tune_and_select(
        split,
        n_splits=args.folds,
        iterations=args.iterations,
        fixed_pair=args.fixed_pair,
        include_xgboost=not args.without_xgboost,
        seed=SEED,
        simulated_lag_minutes=lag,
    )
    importance = explain_validation(selection, split, seed=SEED)
    report = {
        "mode": "validation",
        "checks": checks,
        "configuration": plan,
        "eda_train": eda["overview"],
        "train_size": len(split.train.X),
        "validation_size": len(split.validation.X),
        "excluded_train": split.excluded_train,
        "excluded_validation": split.excluded_validation,
        "classifier": selection.classifier_name,
        "regressor": selection.regressor_name,
        "validation_scores": selection.scores,
        "importance": importance,
    }
    if not args.final:
        return report

    evaluation = evaluate_final(selection, split)
    evaluation["configuration"] = plan
    evaluation["checks"] = checks
    evaluation["eda_train"] = eda["overview"]
    archive = save_run(
        selection, split, evaluation, importance, output_dir=args.output_dir, tracking=args.mlflow
    )
    return {**report, "mode": "final", "test_metrics": evaluation["metrics"], **archive}


def main(argv=None):
    try:
        report = run(argv)
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    except psycopg2.Error as error:
        print(f"Erreur PostgreSQL : {type(error).__name__}", file=sys.stderr)
        return 1
    except (ValueError, RuntimeError, OSError, ImportError) as error:
        print(f"Pipeline ML interrompu : {error}", file=sys.stderr)
        return 1
    return 0 if report.get("checks", {}).get("ready", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
