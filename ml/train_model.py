"""Entrée unique du livrable 5. Les simulations restent hors des modèles servis."""

import argparse
import pandas as pd

from ml.v1.artifacts import export_artifacts, log_mlflow
from ml.v1.demo import demo_targets
from ml.v1.evaluation import (
    evaluate_classifier,
    feature_importances,
    plot_classification,
    plot_feature_importances,
)
from ml.v1.features import map_columns, split_periods, build_features, define_feature_sets
from ml.v1.preprocessing import build_preprocessor
from ml.v1.training import train_classifiers, train_regressors, optimize_xgboost
from shared import config
from shared.database import get_postgres_engine


def load_data():
    with get_postgres_engine().connect() as conn:
        return pd.read_sql("SELECT * FROM gold_ml_features", conn)


def prepare_demo(df):
    columns = map_columns(df)
    train, test = split_periods(df, columns)
    train, test = demo_targets(train, test, columns)
    train, test = build_features(train, test, columns)
    return train, test, columns


def run_demo(df, output, *, tracking=False, iterations=30):
    train, test, columns = prepare_demo(df)
    groups = define_feature_sets(train, columns)
    names = [name for group in groups for name in group]
    X, holdout = train[names].copy(), test[names].copy()
    for col in groups[1]:
        X[col] = X[col].astype(int)
        holdout[col] = holdout[col].astype(int)
    y, y_test = train["is_delayed_sim"], test["is_delayed_sim"]
    if min(y.nunique(), y_test.nunique()) < 2:
        raise ValueError("Deux classes requises dans chaque période")
    weight = (y == 0).sum() / (y == 1).sum()
    prep = build_preprocessor(*groups)
    search = optimize_xgboost(prep, X, y, weight, iterations=iterations)
    best = search.best_estimator_
    baseline = train_classifiers(prep, X, y, holdout, y_test, weight)
    reg, winner = train_regressors(
        prep, X, train["delay_minutes_ml"], holdout, test["delay_minutes_ml"]
    )
    result = evaluate_classifier(best, holdout, y_test)
    metrics = {k: result[k] for k in ("f1", "precision", "recall", "accuracy", "auc_roc")}
    importance = feature_importances(best)
    output.mkdir(parents=True, exist_ok=True)
    label = "XGBoost optimisé"
    plot_classification(
        {**baseline, label: result}, y_test, label, output / "ml_classification.png"
    )
    plot_feature_importances(importance, output / "ml_features.png")
    report = export_artifacts(
        output,
        train,
        columns,
        best,
        reg,
        winner,
        baseline,
        metrics,
        importance,
        X,
        holdout,
        *groups,
    )
    if tracking:
        log_mlflow(output, search, metrics, reg, winner, X, holdout, best)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--demo", action="store_true", required=True, help="Autoriser les cibles simulées"
    )
    parser.add_argument("--mlflow", action="store_true", help="Suivre cette simulation localement")
    args = parser.parse_args()
    output = config.ML_DIR / "demo_output"
    print(f"Simulation uniquement. Résultats dans {output}")
    run_demo(load_data(), output, tracking=args.mlflow)


if __name__ == "__main__":
    main()
