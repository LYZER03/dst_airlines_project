# DST Airlines • Orchestration Airflow

Les six fichiers de [dags/](dags/) définissent sept DAG. Le fichier
`dst_afklm.py` regroupe la collecte quotidienne et le rattrapage.
Configurer la découverte Airflow sur `infra/airflow/dags/` uniquement.

Pour changer un horaire, ouvrez le fichier du traitement dans [dags/](dags/).
Pour vérifier la commande lancée, ouvrez [runners/](runners/).
Les [guides par traitement](guides/) expliquent les réglages et les contrôles.
Par exemple, pour Gold, suivez [le calendrier](dags/dst_gold.py),
[le lanceur](runners/gold_runner.py) puis [le traitement](gold_job.py).

Les sept DAG sont créés en pause, sans rattrapage automatique du calendrier
ni nouvelle tentative de tâche. Chaque DAG accepte une exécution active.
Cette limite ne sérialise pas les DAG différents. Une mise à jour du code ne
remet pas nécessairement en pause un DAG déjà enregistré.

## Calendriers proposés

| DAG | UTC | Rôle | Variable du worker |
| --- | --- | --- | --- |
| dst_afklm_daily | 02 h | J−1, arrivées et départs | DST_AFKLM_DAILY_MODE |
| dst_afklm_backfill | 03 h | Du 25 juin 2026 à J−2, 8 jours maximum | DST_AFKLM_BACKFILL_MODE |
| dst_weather_cdg | 04 h | [Météo](guides/WEATHER.md), jusqu’à 12 jours en attente | DST_WEATHER_MODE |
| dst_opensky_audit | 10 h | [Contrôle LFPG](guides/OPENSKY.md) en lecture seule | DST_OPENSKY_AUDIT_MODE |
| dst_silver_cdg | Manuel | [Bronze vers Silver](guides/SILVER.md) et bilan P1 | DST_SILVER_MODE |
| dst_gold_cdg | Manuel | [Silver vers Gold](guides/GOLD.md) et contrôles P2 | DST_GOLD_MODE |
| dst_ml_cdg | Manuel | [Diagnostic, entraînement et MLflow](guides/ML.md) | DST_ML_MODE |

Les modes sont lus dans l’environnement du worker. Tous valent `simulate`
par défaut. Une simulation réussie signifie seulement que la tâche a produit
son plan sans lancer le traitement métier. Aucun appel fournisseur n’est requis.

AF-KLM utilise la fin de l’intervalle UTC pour calculer J. La météo recalcule
les besoins au moment du passage. La collecte OpenSky reste sur Windows à
05 h UTC avec OAuth2, transfert et import. Le contrôle de 10 h UTC ne remplace
pas le collecteur et ne prouve pas qu’un nouveau cycle a eu lieu.

## Ordre des validations

1. Clôturer P0 en recoupant les journaux Windows et AWS, les dates nouvelles,
   les deux directions LFPG, les preuves d’import et la couverture météo.
   Conserver le cron actif tant que la relève n’a pas été autorisée.
2. Sur une copie fraîche et isolée, valider Silver puis son bilan P1. Figer
   cette copie pour Gold. Ne pas lancer Silver et Gold simultanément.
3. Vérifier Gold en mode `validate-test` avant tout chargement autorisé en
   `execute-test`. Figer Gold avant le diagnostic ML. Conserver le même horizon.
4. Valider le découpage temporel avant entraînement. Réserver le jeu de test
   à l’évaluation finale confirmée. Aucune promotion automatique vers l’API.

Ces étapes sont manuelles. Aucun DAG ne déclenche le suivant. Les traitements
Silver, Gold et ML nécessitent un environnement de test séparé des workers
configurés pour les ingestions de production. L’audit OpenSky en mode `audit`
lit la base locale de production, même si les autres modes restent simulés.

## Vérifications différées sur Linux isolé

Les commandes ci-dessous sont prévues pour un futur essai autorisé, depuis
la racine du dépôt. Les tests métier nécessitent un environnement de développement
avec les dépendances de `requirements/dev.txt`. Ils utilisent des doublures.

```bash
python -m pytest -q tests/airflow
```

Pour tester séparément le chargement des DAG, utiliser un terminal vierge
sans configuration Airflow existante. Python 3.12 et Airflow 3.2.2 sont prévus
par le fichier de dépendances. Les métadonnées SQLite doivent rester temporaires.
Une ligne de simulation peut afficher `--execute` sans exécuter la commande.

```bash
set -eu
export AIRFLOW_HOME="$(mktemp -d)"
python3.12 -m venv "$AIRFLOW_HOME/env"
source "$AIRFLOW_HOME/env/bin/activate"
python -m pip install -r infra/airflow/requirements.txt
export AIRFLOW__CORE__LOAD_EXAMPLES=False
export AIRFLOW__CORE__DAGS_FOLDER="$PWD/infra/airflow/dags"
export PYTHONPATH="$PWD"
export DST_ENV=test DST_PRODUCTION_ENABLED=0
export DST_AFKLM_DAILY_MODE=simulate DST_AFKLM_BACKFILL_MODE=simulate
export DST_WEATHER_MODE=simulate DST_OPENSKY_AUDIT_MODE=simulate
export DST_SILVER_MODE=simulate DST_GOLD_MODE=simulate DST_ML_MODE=simulate
airflow db migrate
airflow dags list-import-errors
airflow dags list
airflow dags test dst_afklm_daily 2026-12-24T02:00:00+00:00
airflow dags test dst_afklm_backfill 2026-12-24T03:00:00+00:00
airflow dags test dst_weather_cdg 2026-12-28T04:00:00+00:00
airflow dags test dst_opensky_audit 2026-12-28T10:00:00+00:00
airflow dags test dst_silver_cdg
airflow dags test dst_gold_cdg
airflow dags test dst_ml_cdg
```

Vérifier la présence de sept identifiants distincts, aucune erreur d’import
et une simulation par tâche. Pour AF-KLM, vérifier le 23 décembre en quotidien
et le 22 décembre inclus pour le rattrapage. Ces essais ne valident pas le
planificateur réel, les droits du worker ni les volumes de données.

## Relève des seuls créneaux AF-KLM et météo

Avant exécution, vérifier la racine du dépôt, le venv, le volume MongoDB actif
et le verrou commun `logs/afklm.lock`. Le worker doit explicitement autoriser
la production avec `DST_ENV=production` et `DST_PRODUCTION_ENABLED=1`.
Laisser `DST_CHECK_ONLY` absent ou à zéro. Un contrôle de configuration seul
ne doit jamais valider une ingestion. Respecter le budget AF-KLM de 88 appels
sur 24 h et l’intervalle de deux secondes. Ne pas désactiver la tâche Windows.

## Avant toute bascule autorisée

1. Sur EC2, vérifier `free -h`, `df -h`, `docker stats --no-stream`, `timedatectl`, `crontab -l`, les sauvegardes et les modifications locales. Mesurer aussi la consommation d'Airflow en essai. Garder cron si la marge est insuffisante.
2. Prévoir une base de métadonnées Airflow dédiée et un exécuteur local sur un seul hôte. Conserver le venv métier séparé. Donner aux processus Airflow le même PYTHONPATH et dossier DAG que ci-dessus. Définir DST_PROJECT_ROOT sur la racine absolue utilisée par cron. Vérifier les droits sur logs et venv/bin/python3. Ne pas utiliser plusieurs copies du dépôt ou workers distants.
3. Vérifier sur copie isolée les deux directions, les quotas, les relances sans doublons et les réservations. Les tests de simulation ne valident pas ces points. Kafka reste indépendant.
4. Traiter un calendrier à la fois. Sauvegarder la crontab, désactiver uniquement la ligne correspondante, attendre la fin des traitements et vérifier la dernière date traitée. Régler la variable associée sur `execute`, recharger les workers puis activer le DAG. Contrôler le prochain créneau UTC et les journaux. Le verrou de run.sh sérialise les traitements mais ne supprime pas les doublons de planification.
5. Contrôler ingestion_logs par date et direction, le budget partagé et logs/ingestion_bronze_*.log ou logs/backfill_*.log ou logs/backfill_weather_*.log. Code 75 ou autre erreur = échec visible, sans nouvelle tentative automatique. Vérifier quota et verrou avant relance.

## Retour à cron

Mettre le DAG en pause, vérifier les tâches en attente et attendre les processus actifs. Remettre son mode à `simulate`, recharger les workers, contrôler les dates déjà couvertes puis restaurer uniquement la ligne cron concernée. Vérifier le prochain passage et les deux directions.
