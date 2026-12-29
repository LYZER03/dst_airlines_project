# DAG ML CDG 2026

Le DAG dst_ml_cdg est manuel, en pause à la création, sans relance automatique.
Il ne dépend pas d’un déclenchement Gold. Attendre la clôture P0 et les
validations Silver et Gold avant tout essai sur données. Utiliser uniquement
la copie PostgreSQL locale dst_gold_test, lue en transaction READ ONLY.

| DST_ML_MODE | Effet |
| --- | --- |
| simulate (défaut) | Journaliser le plan sans lancer Python métier |
| diagnose | Lire Gold et vérifier les découpages sans entraîner |
| train | Diagnostic, entraînement, réglage et sélection sur validation |
| final | Réentraîner, évaluer sur test, archiver et suivre avec MLflow local |

Un diagnostic bloquant fait échouer la tâche. Le mode train ne sauvegarde
aucun modèle. Le mode final réexécute le pipeline P3 complet. Conserver la
même copie figée, le même code, les mêmes dépendances et les mêmes paramètres.

## Configuration du worker Linux

- DST_ENV=test, DST_PRODUCTION_ENABLED absent ou à zéro, DST_PROJECT_ROOT absolu.
- Environnement métier .venv avec les dépendances Gold et ML.
- DST_GOLD_TEST_PORT et DST_GOLD_HORIZON_MINUTES identiques au traitement Gold.
  Authentification par PGUSER et fichier local protégé PGPass via PGPASSFILE.
- DST_ML_VALIDATION_START et DST_ML_TEST_START explicites au format ISO avec
  fuseau. La validation précède le test. Aucune date n’est déduite du nombre de journées disponibles.
- DST_ML_FOLDS et DST_ML_ITERATIONS reprennent les défauts de P3, 3 et 4.
  DST_ML_XGBOOST vaut 1 par défaut, 0 pour exclure cette famille.
- DST_ML_FIXED_PAIR vaut 0 par défaut. Avec 1, le worker transmet
  `--fixed-pair` et exige DST_ML_XGBOOST=1. En mode train ou final, il utilise
  la régression logistique cyclique sans mois et XGBoost quantile (médiane).
  DST_ML_ITERATIONS reste un entier positif, sans effet sur ce choix.
  Le mode diagnose ne lance aucun entraînement.
- Le mode simulate reste sans effet métier, même avec DST_ML_FIXED_PAIR=1.
  Une copie Gold portant le suffixe `-simlag60` reste incompatible.
- Aucun délai simulé. Le pipeline vérifie la compatibilité avec l’horizon Gold.

## Évaluation finale uniquement

Après validation du protocole et accord, réserver un identifiant manuel
Airflow unique. DST_ML_FINAL_RUN_ID doit correspondre exactement à cet identifiant.
La tâche refuse les tentatives suivantes. Ne pas effacer puis rejouer la tâche.
Ce garde-fou ne remplace pas le suivi des évaluations sur le même jeu de test.

DST_ML_OUTPUT_DIR doit être un chemin absolu local hors Git. P3 y écrit les
archives datées, tracking.db et mlruns. Aucun déploiement automatique vers
l’API. En cas d’échec MLflow, examiner l’archive conservée avant toute décision.
Revenir au mode simulate et retirer la confirmation après usage.
