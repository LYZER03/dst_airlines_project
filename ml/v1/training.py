import numpy as np
from sklearn.base import clone
from sklearn.pipeline import Pipeline
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.model_selection import RandomizedSearchCV, TimeSeriesSplit
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from xgboost import XGBClassifier, XGBRegressor
from scipy.stats import randint, uniform
from ml.v1.evaluation import evaluate_classifier

RANDOM_STATE = 42


def train_classifiers(preprocessor, X_train, y_train, X_test, y_test, class_weight):
    results = {}
    for name, model in [
        (
            "Random Forest",
            RandomForestClassifier(
                n_estimators=200, class_weight="balanced", random_state=RANDOM_STATE, n_jobs=2
            ),
        ),
        (
            "XGBoost",
            XGBClassifier(
                n_jobs=1,
                n_estimators=200,
                learning_rate=0.05,
                max_depth=5,
                scale_pos_weight=class_weight,
                random_state=RANDOM_STATE,
                eval_metric="logloss",
                verbosity=0,
            ),
        ),
    ]:
        pipe = Pipeline([("prep", clone(preprocessor)), ("model", model)])
        pipe.fit(X_train, y_train)
        results[name] = evaluate_classifier(pipe, X_test, y_test)
        print(f"  {name:<15} F1={results[name]['f1']:.4f} AUC={results[name]['auc_roc']:.4f}")
    return results


def train_regressors(preprocessor, X_train, y_train, X_test, y_test):
    # Sélection sur la fin du train uniquement, puis réajustement sur tout le train.
    fit, validation = list(TimeSeriesSplit(n_splits=5).split(X_train))[-1]
    scores = {}
    results = {}
    for name, model in [
        (
            "Random Forest",
            RandomForestRegressor(n_estimators=200, random_state=RANDOM_STATE, n_jobs=2),
        ),
        (
            "XGBoost",
            XGBRegressor(
                n_jobs=1,
                n_estimators=200,
                learning_rate=0.05,
                max_depth=5,
                random_state=RANDOM_STATE,
                eval_metric="mae",
                verbosity=0,
            ),
        ),
    ]:
        pipe = Pipeline([("prep", clone(preprocessor)), ("model", model)])
        pipe.fit(X_train.iloc[fit], y_train.iloc[fit])
        scores[name] = mean_absolute_error(
            y_train.iloc[validation], pipe.predict(X_train.iloc[validation])
        )
        pipe.fit(X_train, y_train)
        preds = pipe.predict(X_test)
        results[name] = {
            "mae": mean_absolute_error(y_test, preds),
            "rmse": float(np.sqrt(mean_squared_error(y_test, preds))),
            "r2": r2_score(y_test, preds),
            "pipeline": pipe,
            "preds": preds,
        }
        print(f"  {name:<15} MAE={results[name]['mae']:.2f} min R2={results[name]['r2']:.4f}")
    return results, min(scores, key=scores.get)


def optimize_xgboost(preprocessor, X_train, y_train, class_weight, *, iterations=30):
    """RandomizedSearchCV sur 30 combinaisons, validation croisée TimeSeriesSplit
    (5 folds) pour respecter l'ordre chronologique du train."""
    param_dist = {
        "model__n_estimators": randint(100, 500),
        "model__max_depth": randint(3, 9),
        "model__learning_rate": uniform(0.01, 0.19),
        "model__subsample": uniform(0.6, 0.4),
        "model__colsample_bytree": uniform(0.6, 0.4),
        "model__min_child_weight": randint(1, 8),
        "model__gamma": uniform(0, 0.4),
        "model__reg_alpha": uniform(0, 0.3),
        "model__reg_lambda": uniform(0.5, 2.0),
    }
    xgb_pipe = Pipeline(
        [
            ("prep", preprocessor),
            (
                "model",
                XGBClassifier(
                    n_jobs=1,
                    scale_pos_weight=class_weight,
                    random_state=RANDOM_STATE,
                    eval_metric="logloss",
                    verbosity=0,
                ),
            ),
        ]
    )
    search = RandomizedSearchCV(
        xgb_pipe,
        param_distributions=param_dist,
        n_iter=iterations,
        cv=TimeSeriesSplit(n_splits=5),
        scoring="f1",
        random_state=RANDOM_STATE,
        n_jobs=2,
        verbose=1,
    )
    print(f"Optimisation XGBoost ({iterations} itérations x 5 folds temporels)...")
    search.fit(X_train, y_train)
    print("Meilleurs paramètres :")
    for k, v in search.best_params_.items():
        print(f"  {k.replace('model__', ''):20s} = {v}")
    return search
