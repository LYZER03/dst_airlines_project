"""Expanding daily folds and bounded, sequential model search."""

import sys
from time import perf_counter
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.ensemble import (
    HistGradientBoostingClassifier,
    HistGradientBoostingRegressor,
    RandomForestClassifier,
)
from sklearn.linear_model import HuberRegressor, LogisticRegression
from sklearn.model_selection import TimeSeriesSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder

from ml.v3.extract import CATEGORIES, FEATURES, VALIDATION, split
from ml.v3.training import evaluate, pipeline as v3_pipeline

CLASS = "classification"
REG = "regression"


def prepare(frame):
    # Match the order and retained row indices of V3 prepare_dataset.
    parts, report = split(frame)
    times = frame[["movement_id", "decision_utc", "actual_utc"]].copy()
    for col in ("decision_utc", "actual_utc"):
        times[col] = pd.to_datetime(times[col], utc=True)
    times = times.sort_values(["decision_utc", "movement_id"]).reset_index(drop=True)
    train = parts["train"]
    folds = []
    t = times.loc[train[0].index]
    days = pd.DatetimeIndex(t.decision_utc.dt.normalize().unique()).sort_values()
    report["folds"] = []
    for _, future in TimeSeriesSplit(n_splits=3).split(days):
        start = days[future[0]]
        end = days[future[-1] + 1] if future[-1] + 1 < len(days) else VALIDATION
        known = t.actual_utc < start
        held = (t.decision_utc >= start) & (t.decision_utc < end) & (t.actual_utc < end)
        # actual > decision already enforced. Purge late arrivals at both boundaries.
        a, b = [tuple(s.loc[mask] for s in train) for mask in (known, held)]
        if any(batch[1].nunique() != 2 for batch in (a, b)):
            raise ValueError("Both classes required in each temporal fold")
        folds.append((a, b))
        report["folds"].append(
            dict(
                start=start.isoformat(), end=end.isoformat(), train=len(a[0]), validation=len(b[0])
            )
        )
    return train, parts["validation"], folds, report


def cycles(x):
    h = x.iloc[:, 0].to_numpy(dtype=float) * 2 * np.pi / 24
    d = (x.iloc[:, 1].to_numpy(dtype=float) - 1) * 2 * np.pi / 7
    return np.column_stack([np.sin(h), np.cos(h), np.sin(d), np.cos(d)])


def pipeline(model):
    prep = ColumnTransformer(
        [
            (
                "airports",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False, dtype=np.float32),
                list(CATEGORIES),
            ),
            ("cycles", FunctionTransformer(cycles), list(FEATURES[3:5])),
        ]
    )
    return Pipeline([("prep", prep), ("model", clone(model))])


def pool():
    from xgboost import XGBClassifier, XGBRegressor
    from ml.v2.training import logistic_params

    seed = dict(random_state=42)
    serial = dict(**seed, n_jobs=1)
    hist = dict(**seed, max_iter=75, early_stopping=False)
    boost = dict(**serial, tree_method="hist", n_estimators=90, learning_rate=0.07)
    param, values = next(iter(logistic_params(0.1, 1.0).items()))
    return {
        CLASS: {
            "dummy": [DummyClassifier(strategy="prior")],
            "logistic": [
                LogisticRegression(max_iter=1500, **{param.split("__")[1]: v}) for v in values
            ],
            "forest": [
                RandomForestClassifier(
                    **serial, n_estimators=80, min_samples_leaf=leaf, max_depth=depth
                )
                for leaf, depth in [(4, 18), (12, None)]
            ],
            "hist": [
                HistGradientBoostingClassifier(**hist, max_leaf_nodes=n, l2_regularization=l2)
                for n, l2 in [(15, 1), (31, 5)]
            ],
            "xgboost": [XGBClassifier(**boost, max_depth=n) for n in (3, 6)],
        },
        REG: {
            "dummy": [DummyRegressor(strategy="median")],
            "huber": [HuberRegressor(max_iter=500, epsilon=1.1)],
            "hist_absolute": [
                HistGradientBoostingRegressor(**hist, loss="absolute_error", max_leaf_nodes=15)
            ],
            "hist_q50": [
                HistGradientBoostingRegressor(
                    **hist, loss="quantile", quantile=0.5, max_leaf_nodes=31
                )
            ],
            "xgb_absolute": [XGBRegressor(**boost, max_depth=4, objective="reg:absoluteerror")],
            "xgb_pseudohuber": [
                XGBRegressor(
                    **boost,
                    max_depth=4,
                    objective="reg:pseudohubererror",
                    huber_slope=10,
                    base_score=0.0,
                )
            ],
        },
    }


def fit(estimator, task, batch):
    return estimator.fit(batch[0], batch[1 if task == CLASS else 2])


def score(task, metrics):
    return metrics["average_precision"] if task == CLASS else -metrics["mae"]


def select(train, validation, folds):
    results, cv, winners, fitted, timing = {}, {}, {}, {}, {}
    for task, families in pool().items():
        best = float("-inf")
        results[task], cv[task] = {}, {}
        for name, models in families.items():
            print(f"{task}: {name} ({len(models)} configurations)", file=sys.stderr, flush=True)
            tic = perf_counter()
            trials = []
            for model in models:
                scores = [evaluate(task, fit(pipeline(model), task, a), b) for a, b in folds]
                trials.append(
                    dict(
                        model=repr(model),
                        folds=scores,
                        objective=float(np.mean([score(task, m) for m in scores])),
                    )
                )
            idx = max(range(len(trials)), key=lambda i: trials[i]["objective"])
            cv[task][name] = dict(trials=trials, selected=idx)
            estimator = fit(pipeline(models[idx]), task, train)
            metrics = evaluate(task, estimator, validation)
            results[task][name] = metrics
            # Dummy first: a tie never displaces the reference.
            if score(task, metrics) > best:
                best, winners[task], fitted[task] = score(task, metrics), name, estimator
            timing[name + "_" + task] = perf_counter() - tic
    # Refit the exact V3 classification winner on the same split for a paired comparison.
    reference = fit(
        v3_pipeline(
            RandomForestClassifier(n_estimators=100, min_samples_leaf=5, random_state=42, n_jobs=1),
            False,
        ),
        CLASS,
        train,
    )
    baseline = {CLASS: evaluate(CLASS, reference, validation), REG: results[REG]["dummy"]}
    return dict(
        validation=results, cv=cv, winners=winners, seconds=timing, v3_reference=baseline
    ), fitted
