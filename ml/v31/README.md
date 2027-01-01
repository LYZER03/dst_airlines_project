# CDG 2026 — Comparaison rétrospective V3.1

Depuis la racine du dépôt, avec le même environnement Python et le même compte PostgreSQL en lecture seule que la V3, vérifier les effectifs et les trois fenêtres temporelles.

```bash
python3 -m ml.v31.train_model
```

Pour entraîner les modèles et enregistrer les résultats dans MLflow sur la VM, utiliser le mode suivant.

```bash
umask 077
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
python3 -m ml.v31.train_model --train --mlflow
```

Les résultats restent sous `/home/ubuntu/dst_data/ml/v31`. Chaque lancement crée une archive distincte avec les deux pipelines Joblib et le rapport complet `report.json`. Le suivi utilise `tracking.db` et l’expérience `dst_cdg_v31_retrospective`. La sortie terminal omet les essais détaillés par pli. Les lignes de progression vont sur la sortie d’erreur.

## Protocole

1. Reprendre le découpage V3 à H-60 et les contrôles d’intégrité Gold. Les horaires sont les valeurs finales. L’heure de réalisation sert de date de disponibilité rétrospective. La disponibilité opérationnelle à H-60 reste à établir.
2. Partager les journées UTC de décision antérieures au 1er août en trois plis à apprentissage croissant. Les jours absents ne sont pas imputés. Chaque pli exclut les cibles réalisées à la coupure ou après. Les transformations sont ajustées sur le passé du pli.
3. Comparer deux réglages par classifieur hors référence, et des régressions robustes à paramètres fixes. La moyenne des scores des trois plis départage les réglages. Le score de recherche des régressions est l’opposé de la MAE.
4. Réentraîner chaque candidat retenu sur le train complet. Sur la validation, sélectionner la précision moyenne la plus haute en classification et la MAE la plus faible en régression. La référence naïve gagne les égalités. Le champ `v3_reference` fournit les métriques du Random Forest V3 réentraîné et du prédicteur médian sur ce même lot.
5. Les six champs V3 restent acceptés en entrée. Le mois est ignoré dans la V3.1. L’heure et le jour de semaine sont encodés en sinus et cosinus. Aucune valeur extrême éligible n’est tronquée.
6. La V3.1 lit les données de décembre pour les contrôles et les effectifs du découpage V3. Elle ne les utilise ni pour ajuster les modèles ni pour calculer des performances. Aucune option d’évaluation finale dans cette commande.

## Lire le rapport

Les scores F1 et rappel du tableau de validation utilisent 0,5. Le seuil optimisé maximise F1 sur cette même validation, avec préférence pour le plus haut seuil en cas d’égalité. Ce score est exploratoire. Pour reproduire la décision, comparer la colonne 1 de `predict_proba` au seuil `diagnostics.optimized.threshold` avec l’opérateur `>=`. Le seuil ne modifie pas la méthode `predict` du pipeline.

La matrice de confusion suit l’ordre des classes 0, 1, lignes réelles et colonnes prédites. Les classes de calibration regroupent les probabilités par dixième. L’importance par permutation utilise trois répétitions sur un échantillon commun d’au plus 2 000 vols de validation. Les erreurs par tranche sont calculées sur les retards réels. Les métriques par sens concernent le modèle global.

Comparer les résultats à la V3 et à la médiane avant toute décision de déploiement. Aucun déploiement automatique.
