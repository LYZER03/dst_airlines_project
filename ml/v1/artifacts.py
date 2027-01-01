"""Export séparé des expériences simulées."""

import os
import json
import joblib


def export_artifacts(
    output,
    df,
    C,
    best_opt,
    reg_results,
    best_reg,
    clf_results,
    metrics_final,
    fi_df,
    X_train,
    X_test,
    num_features,
    bool_features,
    cat_ordinal,
    cat_ohe,
):
    OUTPUT_DIR = output / "models"
    OUTPUT_DIR.mkdir(exist_ok=True, parents=True)

    joblib.dump(best_opt, f"{OUTPUT_DIR}/xgb_classifier.pkl")
    joblib.dump(reg_results[best_reg]["pipeline"], f"{OUTPUT_DIR}/xgb_regressor.pkl")
    fi_df.to_csv(f"{OUTPUT_DIR}/feature_importances.csv", index=False)

    # Métriques pour le dashboard (onglet Performances ML)
    metrics_out = {
        "target_source": "demo",
        "classification": {
            "XGBoost optimisé": metrics_final,
            **{
                name: {k: float(r[k]) for k in ("f1", "precision", "recall", "accuracy", "auc_roc")}
                for name, r in clf_results.items()
            },
        },
        "regression": {
            name: {k: float(r[k]) for k in ("mae", "rmse", "r2")} for name, r in reg_results.items()
        },
        "best_regressor": best_reg,
        "split": "temporal (Jan-Août train | Sep test)",
        "train_size": len(X_train),
        "test_size": len(X_test),
    }
    with open(output / "model_metrics.json", "w") as f:
        json.dump(metrics_out, f, indent=2)

    # Métadonnées d'inférence : permet au dashboard de reconstruire une
    # ligne de features complète (médianes/modes en valeurs par défaut)
    defaults = {}
    for c in num_features:
        defaults[c] = float(df[c].median() if df[c].notna().any() else 0.0)
    for c in bool_features:
        defaults[c] = int(df[c].mode().iloc[0])
    for c in cat_ordinal + cat_ohe:
        defaults[c] = str(df[c].mode().iloc[0])

    meta = {
        "target_source": "demo",
        "columns": C,
        "num_features": num_features,
        "bool_features": bool_features,
        "cat_ordinal": cat_ordinal,
        "cat_ohe": cat_ohe,
        "all_features": num_features + bool_features + cat_ordinal + cat_ohe,
        "defaults": defaults,
        "conditions": ["Clear", "Cloudy", "Rainy", "Foggy", "Snowy", "Stormy"],
        "origins": (sorted(df[C["origin"]].dropna().unique().tolist())[:50] if C["origin"] else []),
        "hourly_q75": float(df[C["hourly"]].quantile(0.75)) if C["hourly"] else None,
        "hourly_q90": float(df[C["hourly"]].quantile(0.90)) if C["hourly"] else None,
    }
    with open(f"{OUTPUT_DIR}/model_meta.json", "w") as f:
        json.dump(meta, f, indent=2, allow_nan=False)

    print("Artefacts exportés : models/*.pkl, model_metrics.json, models/model_meta.json")
    return metrics_out


def log_mlflow(output, search, metrics_final, reg_results, best_reg, X_train, X_test, best_opt):
    try:
        import mlflow
        import mlflow.sklearn
        from mlflow.models.signature import infer_signature

        mlflow.set_tracking_uri("sqlite:///" + (output / "mlflow.db").resolve().as_posix())
        mlflow.set_experiment("dst_airlines_demo")

        with mlflow.start_run(run_name="XGBoost_TemporalSplit_Optimized") as run:
            mlflow.log_params({k.replace("model__", ""): v for k, v in search.best_params_.items()})
            mlflow.log_param("split_type", "temporal")
            mlflow.log_param("train_period", "Jan-Août 2025")
            mlflow.log_param("test_period", "Sep 2025")
            mlflow.log_param("train_size", len(X_train))
            mlflow.log_param("test_size", len(X_test))
            mlflow.log_param("source", "PostgreSQL gold_ml_features")

            mlflow.log_metrics(
                {
                    "f1_score": metrics_final["f1"],
                    "precision": metrics_final["precision"],
                    "recall": metrics_final["recall"],
                    "accuracy": metrics_final["accuracy"],
                    "auc_roc": metrics_final["auc_roc"],
                    "reg_mae": reg_results[best_reg]["mae"],
                    "reg_rmse": reg_results[best_reg]["rmse"],
                }
            )

            for img in (str(output / "ml_classification.png"), str(output / "ml_features.png")):
                if os.path.exists(img):
                    mlflow.log_artifact(img)
            mlflow.log_artifact(output / "model_metrics.json")

            sig = infer_signature(X_train, best_opt.predict(X_train))
            mlflow.sklearn.log_model(
                best_opt,
                "model",
                signature=sig,
                registered_model_name="dst_airlines_demo_classifier",
            )

            print(f"MLflow run : {run.info.run_id}")
            print("Modèle enregistré : dst_airlines_demo_classifier")
    except Exception as e:
        print(f"MLflow indisponible ({e}) - modèles sauvegardés localement")
