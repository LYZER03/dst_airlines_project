"""Diagnostic en mémoire, sans ajustement ni mesure des performances du test."""

from .eda import training_mask
from .preprocessing import _utc, split_dataset
from .tuning import temporal_folds


def diagnose(data, *, validation_start, test_start, n_splits, simulated_lag_minutes=None):
    first, second = _utc(validation_start), _utc(test_start)
    if first >= second:
        raise ValueError("Coupures non chronologiques")
    decision = data.metadata["decision_utc"]
    pending = data.metadata["actual_utc"].gt(decision)
    report = {
        "ready": False,
        "mode": "strict" if simulated_lag_minutes is None else "simulated",
        "requested_folds": n_splits,
        "folds": [],
    }
    for name, period, cutoff in (
        ("train", decision.lt(first), first),
        ("validation", decision.ge(first) & decision.lt(second), second),
    ):
        usable = period & training_mask(
            data, cutoff_utc=cutoff, simulated_lag_minutes=simulated_lag_minutes
        )
        report[name] = {
            "total": int(period.sum()),
            "already_occurred": int((period & ~pending).sum()),
            "labels_unavailable": int((period & pending & ~usable).sum()),
            "usable": int(usable.sum()),
            "days": int(decision[usable].dt.tz_convert("UTC").dt.normalize().nunique()),
            "classes": int(data.y_class[usable].nunique()),
        }
    report["test_already_occurred"] = int((decision.ge(second) & ~pending).sum())
    try:
        split = split_dataset(
            data,
            validation_start=first,
            test_start=second,
            simulated_lag_minutes=simulated_lag_minutes,
        )
        if report["validation"]["classes"] != 2:
            raise ValueError("Deux classes requises en validation")
        folds = temporal_folds(
            split.train, n_splits=n_splits, simulated_lag_minutes=simulated_lag_minutes
        )
    except ValueError as exc:
        report["reason"] = str(exc)
        return report
    dates = split.train.metadata["decision_utc"]
    report["folds"] = [
        {
            "start": dates.iloc[score].min().isoformat(),
            "train": len(fit),
            "score": len(score),
            "labels_unavailable": int((dates < dates.iloc[score].min()).sum()) - len(fit),
        }
        for fit, score in folds
    ]
    report["ready"] = True
    return report
