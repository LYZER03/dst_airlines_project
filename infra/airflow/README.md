# Étape E — relève progressive de cron

Deux DAG en pause à la création, simulation par défaut. Premier créneau possible le 24 décembre 2026 UTC. Chaque tâche utilise la fin de son intervalle UTC, y compris lors d'une relance. Aucun rattrapage automatique du calendrier Airflow.

| DAG | UTC | Travail | Variable du worker |
| --- | --- | --- | --- |
| dst_afklm_daily | 02 h | J−1, deux directions | DST_AFKLM_DAILY_MODE |
| dst_afklm_backfill | 03 h | 25/06/2026 à J−2, 8 jours maximum | DST_AFKLM_BACKFILL_MODE |

## Essai Linux isolé, depuis la racine du dépôt

Utiliser Python 3.12 dans un terminal sans configuration Airflow existante. SQLite temporaire pour les métadonnées de test uniquement. La simulation affiche les arguments sans lancer le script, même si la ligne affichée contient `--execute`.

```bash
export AIRFLOW_HOME="$(mktemp -d)"
python3.12 -m venv "$AIRFLOW_HOME/env"
source "$AIRFLOW_HOME/env/bin/activate"
python -m pip install -r infra/airflow/requirements.txt
export AIRFLOW__CORE__LOAD_EXAMPLES=False
export AIRFLOW__CORE__DAGS_FOLDER="$PWD/infra/airflow/dags"
export PYTHONPATH="$PWD"
export DST_AFKLM_DAILY_MODE=simulate DST_AFKLM_BACKFILL_MODE=simulate
python -m unittest discover -s tests -p test_airflow_runner.py
airflow db migrate
airflow dags test dst_afklm_daily 2026-12-24T02:00:00+00:00
airflow dags test dst_afklm_backfill 2026-12-24T03:00:00+00:00
```

Attendu dans les logs Airflow — SIMULATION, 23 décembre pour le quotidien, 22 décembre inclus pour le rattrapage. Aucun client métier chargé.

## Avant toute bascule autorisée

1. Sur EC2, vérifier `free -h`, `df -h`, `docker stats --no-stream`, `timedatectl`, `crontab -l`, les sauvegardes et les modifications locales. Mesurer aussi la consommation d'Airflow en essai. Garder cron si la marge est insuffisante.
2. Prévoir une base de métadonnées Airflow dédiée et un exécuteur local sur un seul hôte. Conserver le venv métier séparé. Donner aux processus Airflow le même PYTHONPATH et dossier DAG que ci-dessus. Définir DST_PROJECT_ROOT sur la racine absolue utilisée par cron. Vérifier les droits sur logs et venv/bin/python3. Ne pas utiliser plusieurs copies du dépôt ou workers distants.
3. Vérifier sur copie isolée les deux directions, les quotas, les relances sans doublons et les réservations. Les tests de simulation ne valident pas ces points. Kafka reste indépendant.
4. Traiter un calendrier à la fois. Sauvegarder la crontab, désactiver uniquement la ligne correspondante, attendre la fin des traitements et vérifier la dernière date traitée. Régler la variable associée sur `execute`, recharger les workers puis activer le DAG. Contrôler le prochain créneau UTC et les journaux. Le verrou de run.sh sérialise les traitements mais ne supprime pas les doublons de planification.
5. Contrôler ingestion_logs par date et direction, le budget partagé et logs/ingestion_bronze_*.log ou logs/backfill_*.log. Code 75 ou autre erreur = échec visible, sans nouvelle tentative automatique. Vérifier quota et verrou avant relance.

## Retour à cron

Mettre le DAG en pause, vérifier les tâches en attente et attendre les processus actifs. Remettre son mode à `simulate`, recharger les workers, contrôler les dates déjà couvertes puis restaurer uniquement la ligne cron concernée. Vérifier le prochain passage et les deux directions.
