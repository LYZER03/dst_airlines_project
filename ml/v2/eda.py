"""EDA sur mouvements éligibles avant la coupure de validation, sans accès SQL."""

import pandas as pd

from .extract import Dataset


def training_mask(dataset: Dataset, *, cutoff_utc, simulated_lag_minutes=None):
    """Sélection stricte par défaut. Réutiliser la même règle pour les découpages ML."""
    cutoff = pd.Timestamp(cutoff_utc)
    if pd.isna(cutoff) or cutoff.tzinfo is None:
        raise ValueError("Coupure avec fuseau requise")
    cutoff = cutoff.tz_convert("UTC")
    meta = dataset.metadata
    if not meta.index.is_unique or any(
        not obj.index.equals(meta.index) for obj in (dataset.X, dataset.y_minutes, dataset.y_class)
    ):
        raise ValueError("Index ML non alignés")
    versions = meta["feature_version"]
    if versions.isna().any() or versions.nunique() != 1:
        raise ValueError("Version Gold absente ou mixte")
    version = versions.iloc[0]
    lag = simulated_lag_minutes
    if lag is None:
        if "-simlag" in version:
            raise ValueError("Délai simulé explicite requis")
        available = meta["label_available_utc"]
    else:
        if type(lag) is not int or lag < 0 or not version.endswith(f"-simlag{lag}"):
            raise ValueError("Délai simulé incompatible avec Gold")
        available = meta["actual_utc"] + pd.Timedelta(minutes=lag)
    # Un événement déjà réalisé à l'instant de décision ne reste plus à prédire.
    pending = meta["actual_utc"].gt(meta["decision_utc"])
    return pending & (meta["decision_utc"] < cutoff) & (available < cutoff)


def _summary(frame, keys):
    return (
        frame.groupby(keys, dropna=False, observed=True, sort=True)
        .agg(
            flights=("late", "size"),
            delayed=("late", "sum"),
            delay_rate=("late", "mean"),
            mean_minutes=("minutes", "mean"),
            median_minutes=("minutes", "median"),
            p90_minutes=("minutes", lambda values: values.quantile(0.90)),
            with_history=("has_history", "sum"),
        )
        .reset_index()
    )


def explore(dataset: Dataset, *, cutoff_utc, simulated_lag_minutes=None):
    """Retourner des tableaux pandas. Taux en fractions, avances conservées.

    Les jours absents ne sont pas assimilés à du trafic nul. Les proportions
    portent uniquement sur les mouvements éligibles dont la cible est disponible.
    """
    mask = training_mask(
        dataset, cutoff_utc=cutoff_utc, simulated_lag_minutes=simulated_lag_minutes
    )
    if not mask.any():
        raise ValueError("Aucune cible disponible avant la coupure. Vérifier les dates Silver.")
    x = dataset.X.loc[mask].copy()
    meta = dataset.metadata.loc[mask]
    frame = x.assign(
        late=dataset.y_class.loc[mask],
        minutes=dataset.y_minutes.loc[mask],
        target_date=meta["target_date"],
        has_history=x["prior_route_flights"].fillna(0).gt(0),
    )
    days = pd.to_datetime(meta["target_date"]).dt.normalize()
    span = (days.max() - days.min()).days + 1
    overview = {
        "cutoff_utc": pd.Timestamp(cutoff_utc).tz_convert("UTC").isoformat(),
        "feature_version": meta["feature_version"].iloc[0],
        "simulated_lag_minutes": simulated_lag_minutes,
        "flights": len(frame),
        "observed_days": int(days.nunique()),
        "unobserved_days_in_span": int(span - days.nunique()),
        "delayed": int(frame["late"].sum()),
        "delay_rate": float(frame["late"].mean()),
        "history_coverage": float(frame["has_history"].mean()),
        "both_classes": bool(frame["late"].nunique() == 2),
    }
    return {
        "overview": overview,
        "by_direction": _summary(frame, ["direction"]),
        "by_day": _summary(frame, ["target_date", "direction"]),
        "by_hour": _summary(frame, ["scheduled_hour_utc", "direction"]),
        "by_route": _summary(frame, ["direction", "departure_airport", "arrival_airport"]),
        "variables": pd.DataFrame(
            {
                "missing": x.isna().sum(),
                "missing_rate": x.isna().mean(),
                "distinct": x.nunique(),
            }
        ),
        "distribution": frame["minutes"].describe(percentiles=[0.1, 0.5, 0.9, 0.95]),
    }


def plot_eda(report):
    """Figure en mémoire, sans sauvegarde automatique. Matplotlib requis à cet appel."""
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 2, figsize=(12, 8), constrained_layout=True)
    colors = {"arrival": "#146B78", "departure": "#B95519"}
    labels = {"arrival": "Arrivées", "departure": "Départs"}
    for side, color in colors.items():
        daily = report["by_day"]
        daily = daily[daily["direction"] == side]
        if daily.empty:
            continue
        hourly = report["by_hour"]
        hourly = hourly[hourly["direction"] == side]
        axes[0, 0].scatter(
            pd.to_datetime(daily["target_date"]), daily["flights"], label=labels[side], color=color
        )
        axes[0, 1].scatter(
            hourly["scheduled_hour_utc"], 100 * hourly["delay_rate"], color=color
        )
    axes[0, 0].set_title("Mouvements éligibles par jour observé")
    axes[0, 0].tick_params(axis="x", labelrotation=35)
    axes[0, 0].legend()
    axes[0, 1].set(title="Retards par heure prévue (%)", xlabel="Heure UTC", ylim=(0, 100))
    groups = report["by_direction"]
    axes[1, 0].bar(
        [labels[d] for d in groups["direction"]],
        100 * groups["delay_rate"],
        color=[colors[d] for d in groups["direction"]],
    )
    axes[1, 0].set(title="Retards strictement supérieurs à 15 min (%)", ylim=(0, 100))
    missing = report["variables"]["missing_rate"].sort_values()
    axes[1, 1].barh(missing.index, 100 * missing, color="#45617A")
    axes[1, 1].set(title="Valeurs manquantes (%)", xlim=(0, 100))
    fig.suptitle("CDG 2026 • Entraînement • " + report["overview"]["feature_version"])
    return fig
