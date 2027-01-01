# Expériences ML du livrable 5

## Quelle version ouvrir ?

| Mon objectif | Version et point d’entrée | Données et effets de la commande |
|---|---|---|
| Comprendre les prédictions de la page historique ou le traitement Airflow | **[V2](v2/train_model.py)** | Le [plan hors ligne](#premier-essai-hors-ligne) ne contacte aucune base. Le diagnostic et l’entraînement lisent `dst_gold_test`. |
| Rejouer le notebook 2025 ou comprendre Dash | [V1](train_model.py) et [ses fonctions](v1/) | `python -m ml.train_model --demo` lit `gold_ml_features` dans PostgreSQL, simule les retards et écrit dans `ml/demo_output/`. |
| Comparer des modèles à une heure du vol sur le lot de production | [V3](v3/train_model.py) | Sans option, le diagnostic lit `dst_db` sur la VM. Avec `--train`, il enregistre les modèles. Ajouter `--final` pour évaluer sur le jeu de test. |
| Comparer les résultats à V3 et régler le seuil d’alerte | [V3.1](v31/README.md) | Même lecture de production que V3. Le choix du seuil se fait sur la validation. Cette commande ne propose pas `--final`. |

## Première visite · suivre une prédiction

Commencer par **V2** pour comprendre les résultats de la page historique. Deux modèles répondent à deux questions différentes. Le classifieur estime si le retard dépassera 15 minutes. Le régresseur estime l’écart en minutes entre l’horaire réel et l’horaire prévu.

Exemple fictif avec un vol prévu à 10 h et arrivé à 10 h 20. À 9 h, on aurait demandé une prédiction à une heure du vol. Après l’arrivée, on connaît les deux réponses réelles, classe 1 et retard de 20 minutes. Si le régresseur avait annoncé 12 minutes, son erreur absolue aurait été de 8 minutes. La MAE est la moyenne de ces erreurs sur les vols évalués.

| Question | Où regarder | Ce qu’il faut vérifier |
|---|---|---|
| Quels vols entrent dans le modèle ? | [Extraction Gold](v2/extract.py) | Chaque mouvement éligible a une ligne ML cohérente. Le retard réel ne fait pas partie des informations fournies au modèle. |
| Quand apprend-il ? | [Déroulement de V2](v2/train_model.py) | L’entraînement précède la validation, puis le test. Le diagnostic peut bloquer l’entraînement. |
| Comment choisit-on les modèles ? | [Sélection](v2/tuning.py) | La recherche compare les candidats sur des périodes successives. Avec `--fixed-pair`, les deux modèles sont déjà choisis. |
| Comment lire les résultats ? | [Évaluation](v2/evaluation.py) | Le rappel mesure la part des retards détectés. La précision mesure la part des alertes correctes. La MAE s’exprime en minutes. |
| Comment retrouver une expérience ? | [Archivage](v2/artifacts.py) | Comparer les périodes, les variables et les modèles avant de comparer les scores. |

### Premier essai hors ligne

Depuis la racine du dépôt, avec les [dépendances ML](../requirements/ml.txt) installées, afficher le plan du lot de référence. Cette commande ne lit aucune base et ne crée aucun modèle.

```sh
python -m ml.v2.train_model --fixed-pair --horizon-minutes 60 --simulated-lag-minutes 60 --validation-start 2026-07-23T00:00:00+00:00 --test-start 2026-12-01T00:00:00+00:00 --folds 3
```

Le résultat attendu contient `"mode": "plan"` et `"iterations": 0`. La paire fixe désactive la recherche de paramètres. Les deux valeurs de 60 minutes ont des sens différents.

- `horizon_minutes` indique combien de temps **avant** l’horaire prévu la prédiction est demandée.
- `simulated_lag_minutes` suppose qu’un résultat passé devient disponible 60 minutes **après** l’événement réel, au plus tôt à l’horaire prévu. Cette disponibilité est simulée.

### Lire une expérience MLflow existante

1. Dans l’expérience `dst_airlines_cdg_2026`, retrouver l’exécution par son identifiant `mlflow_run_id` si le suivi a été activé. Sinon, utiliser le dossier local indiqué par `archive` lors de l’évaluation finale.
2. Ouvrir `metadata.json` pour relever `classifier`, `regressor`, `feature_version`, `history_mode` et `periods`. Vérifier que les périodes et le mode d’historique correspondent au lot étudié.
3. Comparer les candidats dans `validation_scores.json`. Lire les résultats finaux dans `evaluation.json`, sous `metrics.overall`. Garder le test de décembre pour le bilan final. Ne pas s’en servir pour choisir un seuil ou régler le modèle.

Le mode `--diagnose` lit Gold. Le mode `--train` entraîne et évalue sur la validation. En V2, seuls `--train --final --output-dir` avec un dossier explicite produisent l’archive finale. Ajouter `--mlflow` à cette étape pour enregistrer l’expérience.

V3 et V3.1 partagent [l’extraction](v3/extract.py) et [l’archivage](v3/artifacts.py). Leurs expériences MLflow restent distinctes, `dst_cdg_v3_retrospective` et `dst_cdg_v31_retrospective`. Leur accès à la production est en lecture seule.

## Modèles V2 sur les données Gold 2026

Le module [ml.v2.train_model](v2/train_model.py) lit la table
`dst_gold.gold_ml_features_v2` dans la base de test `dst_gold_test`.
Le mode `--diagnose` contrôle les périodes avant tout entraînement.
Consulter les [paramètres du traitement ML](../infra/airflow/guides/ML.md) pour les prérequis.

Pour reproduire le diagnostic du lot de décembre 2026, configurer la connexion de test
et exécuter depuis la racine du dépôt avec les dépendances de `requirements/ml.txt` :

```sh
python -m ml.v2.train_model --diagnose --fixed-pair --horizon-minutes 60 --simulated-lag-minutes 60 --validation-start 2026-07-23T00:00:00+00:00 --test-start 2026-12-01T00:00:00+00:00 --folds 3
```

La disponibilité de l’historique est simulée. Les modèles issus de cet essai restent expérimentaux.

## Pipeline V1 et notebook de démonstration

Le [notebook principal](../notebooks/L5_ML.ipynb) utilise les mêmes fonctions que la CLI.
Son exemple autonome fonctionne sans base. La commande suivante lit la table PostgreSQL
gold_ml_features existante et demande une autorisation explicite de simuler les retards.

```sh
python -m pip install -r requirements/ml.txt
python -m ml.train_model --demo
```

L’ancien point d’entrée `python -m ml.ml_pipeline --demo` appelle le même pipeline.
Ajouter `--mlflow` pour activer le suivi local dans ml/demo_output/mlflow.db.
Les modèles, métadonnées, graphiques et métriques de simulation sont isolés dans
ml/demo_output/. L’API et Dash conservent leurs chemins existants. Les métriques
historiques versionnées restent celles d’une ancienne simulation.

### Protocole

- Janvier à août 2025 UTC pour l’apprentissage, septembre 2025 UTC pour le test.
- Les seuils de trafic et le seuil du score simulé sont calibrés sur l’apprentissage.
- Les historiques avion et origine couvrent respectivement 7 et 30 jours, sans le vol courant
  ni les vols simultanés. Seules les étiquettes d’apprentissage contribuent. Sans antécédent,
  le taux vaut zéro. En septembre, les historiques s’épuisent au fil du temps.
- Le classifieur XGBoost utilise cinq plis temporels. Le régresseur est choisi selon la MAE
  sur le dernier pli du train, puis réajusté. Le nom historique xgb_regressor.pkl peut
  désigner une forêt aléatoire. Consulter best_regressor dans model_metrics.json.
- Le tableau de classification compare deux modèles de référence et XGBoost optimisé.
  La régression est évaluée en minutes avec MAE, RMSE et R².

### Limites

Ces métriques ne mesurent pas la prévision de retards réels. Les cibles simulées
dépendent des variables explicatives. Les seuils synthétiques utilisent toute la période
d’apprentissage, y compris les validations internes. La durée observée et le trafic quotidien
peuvent être indisponibles à l’heure de prédiction. Avant un entraînement réel, valider le
contrat Gold, la disponibilité des variables et des cibles à chaque instant, puis définir
un protocole temporel adapté. Aucun déploiement automatique.

Les [quatre notebooks historiques](https://github.com/LYZER03/dst_airlines_project/tree/345e57dc2ab07cdfe630b69f23b1111a7657a2e8/notebooks)
restent consultables dans le commit précédant la consolidation.
