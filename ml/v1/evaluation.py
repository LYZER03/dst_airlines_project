import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sklearn.metrics import (
    f1_score,
    precision_score,
    recall_score,
    accuracy_score,
    roc_auc_score,
    confusion_matrix,
    ConfusionMatrixDisplay,
    roc_curve,
)

BLUE, LBLUE = "#4a6fa5", "#9db8e0"  # bleus pastel (neutre, train)
GREEN, LGREEN = "#6bbf9a", "#8fd3b6"  # verts pastel (situation normale)
ORANGE, RED = "#ef9b4f", "#e35d5b"  # vigilance / alerte

plt.rcParams.update(
    {
        "figure.facecolor": "white",
        "axes.facecolor": "#f8f9fc",
        "axes.grid": True,
        "grid.color": "#e8ecf4",
        "grid.linewidth": 0.8,
        "axes.edgecolor": "#e3e7f0",
        "text.color": "#33415c",
        "axes.labelcolor": "#33415c",
        "xtick.color": "#5a6781",
        "ytick.color": "#5a6781",
        "font.family": "DejaVu Sans",
        "axes.titlesize": 12,
        "axes.labelsize": 11,
    }
)


def evaluate_classifier(pipe, X, y):
    preds = pipe.predict(X)
    probas = pipe.predict_proba(X)[:, 1]
    return {
        "f1": float(f1_score(y, preds, zero_division=0)),
        "precision": float(precision_score(y, preds, zero_division=0)),
        "recall": float(recall_score(y, preds, zero_division=0)),
        "accuracy": float(accuracy_score(y, preds)),
        "auc_roc": float(roc_auc_score(y, probas)),
        "pipeline": pipe,
        "preds": preds,
        "probas": probas,
    }


def feature_importances(pipe):
    names = pipe.named_steps["prep"].get_feature_names_out()
    values = pipe.named_steps["model"].feature_importances_
    frame = pd.DataFrame({"feature": [n.split("__", 1)[-1] for n in names], "importance": values})
    return frame.nlargest(20, "importance").reset_index(drop=True)


def plot_classification(clf_results, y_test, best_name, path):
    fig, axes = plt.subplots(1, 3, figsize=(18, 5))
    fig.suptitle(
        "Simulation - Train: Jan-Août | Test: Septembre", fontsize=12, fontweight="bold", color=BLUE
    )

    names = list(clf_results.keys())
    x, w = np.arange(len(names)), 0.2
    for i, (metric, color, label) in enumerate(
        [
            ("f1", LBLUE, "F1"),
            ("precision", LGREEN, "Précision"),
            ("recall", ORANGE, "Rappel"),
            ("auc_roc", GREEN, "AUC-ROC"),
        ]
    ):
        vals = [clf_results[n][metric] for n in names]
        axes[0].bar(x + (i - 1.5) * w, vals, w, label=label, color=color, edgecolor="white")
    axes[0].axhline(0.70, color=RED, linestyle="--", lw=1.5, label="KPI F1 >= 70%")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(names)
    axes[0].set_ylim(0, 1.1)
    axes[0].legend(fontsize=8)
    axes[0].set_title("Métriques sur le jeu de test")

    cm = confusion_matrix(y_test, clf_results[best_name]["preds"])
    ConfusionMatrixDisplay(cm, display_labels=["À l'heure", "Retardé"]).plot(
        ax=axes[1], colorbar=False, cmap="Blues"
    )
    axes[1].set_title(f"Matrice de confusion - {best_name}")

    for name, color in zip(names, [LBLUE, ORANGE, GREEN]):
        fpr, tpr, _ = roc_curve(y_test, clf_results[name]["probas"])
        axes[2].plot(fpr, tpr, color=color, label=f"{name} ({clf_results[name]['auc_roc']:.3f})")
    axes[2].legend()
    axes[2].plot([0, 1], [0, 1], "k--", lw=1)
    axes[2].set_title("Courbes ROC")

    plt.tight_layout()
    plt.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)


def plot_feature_importances(fi_df, path):
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 7))
    fig.suptitle("Feature Importances - XGBoost optimisé", fontweight="bold", color=BLUE)

    ax1.barh(fi_df["feature"][::-1], fi_df["importance"][::-1], color=LBLUE, edgecolor="white")
    ax1.set_title("Top 20 features (gain XGBoost)")
    ax1.set_xlabel("Importance")

    cumul = fi_df["importance"].cumsum() / max(fi_df["importance"].sum(), 1e-12) * 100
    ax2.plot(range(1, len(fi_df) + 1), cumul.values, marker="o", color=BLUE, linewidth=2)
    ax2.fill_between(range(1, len(fi_df) + 1), cumul.values, alpha=0.15, color=BLUE)
    ax2.axhline(80, color=RED, linestyle="--", lw=1.5, label="80%")
    ax2.axhline(95, color=ORANGE, linestyle="--", lw=1.5, label="95%")
    ax2.set_title("Importance cumulée")
    ax2.set_xlabel("Rang")
    ax2.set_ylabel("%")
    ax2.legend()

    plt.tight_layout()
    plt.savefig(path, dpi=150, bbox_inches="tight")
    plt.close(fig)
