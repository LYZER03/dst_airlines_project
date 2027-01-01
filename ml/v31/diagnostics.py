"""Validation diagnostics. The threshold is chosen on validation, not on December."""

import numpy as np
from sklearn.inspection import permutation_importance
from sklearn.metrics import (
    confusion_matrix,
    precision_recall_curve,
    mean_absolute_error,
    precision_score,
    recall_score,
    f1_score,
)
from .search import CLASS, REG


def threshold_for_f1(labels, prob):
    precision, recall, thresholds = precision_recall_curve(labels, prob)
    f1 = 2 * precision[:-1] * recall[:-1] / np.maximum(precision[:-1] + recall[:-1], 1e-15)
    return float(thresholds[np.flatnonzero(f1 == f1.max())[-1]])


def classification(y, prob, threshold):
    pred = prob >= threshold
    return dict(
        threshold=threshold,
        precision=precision_score(y, pred, zero_division=0),
        recall=recall_score(y, pred, zero_division=0),
        f1=f1_score(y, pred, zero_division=0),
        confusion_matrix=confusion_matrix(y, pred, labels=[0, 1]).tolist(),
    )


def diagnostics(fitted, validation):
    x, y, minutes = validation
    p = fitted[CLASS].predict_proba(x)[:, 1]
    estimated = fitted[REG].predict(x)
    threshold = threshold_for_f1(y, p)
    report = dict(
        at_05=classification(y, p, 0.5),
        optimized=classification(y, p, threshold),
        calibration=[],
        direction={},
        delay_bands={},
        importance={},
    )
    bins = np.minimum((p * 10).astype(int), 9)
    for i in range(10):
        mask = bins == i
        if mask.any():
            report["calibration"].append(
                dict(
                    bin=i,
                    n=int(mask.sum()),
                    predicted=float(p[mask].mean()),
                    observed=float(y[mask].mean()),
                )
            )
    for side in ("arrival", "departure"):
        mask = x.direction.eq(side).to_numpy(dtype=bool)
        if mask.any():
            report["direction"][side] = dict(
                n=int(mask.sum()),
                mae=mean_absolute_error(minutes[mask], estimated[mask]),
                **classification(y[mask], p[mask], threshold),
            )
    for label, mask in {
        "early": minutes < 0,
        "0_to_15": minutes.between(0, 15),
        "over_15_to_60": (minutes > 15) & (minutes <= 60),
        "over_60_to_180": (minutes > 60) & (minutes <= 180),
        "over_180": minutes > 180,
    }.items():
        report["delay_bands"][label] = dict(
            n=int(mask.sum()),
            mae=mean_absolute_error(minutes[mask], estimated[mask]) if mask.any() else None,
        )
    sample = x.sample(n=min(len(x), 2000), random_state=42)
    for task, target, metric in [
        (CLASS, y, "average_precision"),
        (REG, minutes, "neg_mean_absolute_error"),
    ]:
        result = permutation_importance(
            fitted[task],
            sample,
            target.loc[sample.index],
            scoring=metric,
            n_repeats=3,
            random_state=42,
            n_jobs=1,
        )
        report["importance"][task] = {
            k: dict(mean=float(m), std=float(s))
            for k, m, s in zip(
                x.columns, result.importances_mean, result.importances_std, strict=True
            )
        }
    return report
