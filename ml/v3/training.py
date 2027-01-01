"""Ten model families with fixed parameters and a month ablation."""

from math import sqrt

from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
    RandomForestClassifier,
    RandomForestRegressor,
)
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    r2_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from threadpoolctl import threadpool_limits

from .extract import FEATURES


def candidates():
    from xgboost import XGBClassifier, XGBRegressor

    forest = dict(n_estimators=100, min_samples_leaf=5, n_jobs=1, random_state=42)
    hist = dict(max_iter=100, early_stopping=False, random_state=42)
    boost = dict(
        n_estimators=120,
        max_depth=5,
        learning_rate=0.05,
        n_jobs=1,
        tree_method="hist",
        random_state=42,
    )
    return {
        "classification": {
            "dummy": DummyClassifier(strategy="prior"),
            "logistic": LogisticRegression(max_iter=2000),
            "forest": RandomForestClassifier(**forest),
            "hist": HistGradientBoostingClassifier(**hist),
            "xgboost": XGBClassifier(**boost),
        },
        "regression": {
            "dummy": DummyRegressor(strategy="median"),
            "ridge": Ridge(),
            "forest": RandomForestRegressor(**forest),
            "hist": HistGradientBoostingRegressor(**hist),
            "xgboost": XGBRegressor(**boost),
        },
    }


def pipeline(model, month):
    from sklearn.base import clone

    # Treat unseen routes and months as unknown categories, not numeric extrapolations.
    prep = ColumnTransformer(
        [
            (
                "airports",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                list(FEATURES[:3]),
            ),
            ("clock", StandardScaler(), list(FEATURES[3:5])),
        ]
        + (
            [
                (
                    "month",
                    OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                    [FEATURES[-1]],
                )
            ]
            if month
            else []
        )
    )
    return Pipeline([("prep", prep), ("model", clone(model))])


def evaluate(task, model, batch):
    x, labels, minutes = batch
    if task == "classification":
        if labels.nunique() != 2:
            raise ValueError("Both classes required for evaluation")
        p = model.predict_proba(x)[:, 1]
        return dict(
            average_precision=average_precision_score(labels, p),
            roc_auc=roc_auc_score(labels, p),
            brier=brier_score_loss(labels, p),
            f1=f1_score(labels, p >= 0.5, zero_division=0),
            recall=recall_score(labels, p >= 0.5, zero_division=0),
        )
    y = model.predict(x)
    return dict(
        mae=mean_absolute_error(minutes, y),
        rmse=sqrt(mean_squared_error(minutes, y)),
        r2=r2_score(minutes, y),
    )


def compare(train, validation):
    x, labels, minutes = train
    if labels.nunique() != 2:
        raise ValueError("Both classes required for training")
    results, winners, fitted = {}, {}, {}
    pool = candidates()
    with threadpool_limits(limits=1):
        for task, models in pool.items():
            best = float("-inf")
            results[task] = {}
            for name, model in models.items():
                for month in [False] if name == "dummy" else [False, True]:
                    key = name + ("_month" if month else "")
                    estimator = pipeline(model, month)
                    estimator.fit(x, labels if task == "classification" else minutes)
                    metrics = evaluate(task, estimator, validation)
                    results[task][key] = metrics
                    score = (
                        metrics["average_precision"]
                        if task == "classification"
                        else -metrics["mae"]
                    )
                    if score > best:
                        best, winners[task], fitted[task] = score, key, estimator
    return results, winners, fitted
