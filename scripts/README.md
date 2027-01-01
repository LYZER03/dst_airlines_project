# Quel script utiliser ?

Depuis la racine du dépôt, choisir la commande selon la question. Pour comprendre un résultat, commencer par la lecture. Une collecte peut consommer du quota et modifier les données.

| Question | Commande | Effet attendu |
|---|---|---|
| Pourquoi un vol est-il exclu ? | `python -m scripts.gold --demo` | Trois cas fictifs sans serveur, dont une annulation. |
| Combien de mouvements sont exploitables ? | `python -m scripts.gold` | [Bilan Gold 2026](gold.py) en lecture seule sur PostgreSQL de test. |
| Comment lire Gold depuis Windows ? | `.\scripts\gold.ps1` | [Raccourci](gold.ps1) avec le tunnel ouvert. [Configuration](../docs/prise-en-main.md) |
| Les arrivées et les départs du jour sont-ils présents ? | `python -m scripts.diagnostics.audit_cdg --date 2026-12-21` | [Audit CDG](diagnostics/audit_cdg.py) sur MongoDB. Remplacer la date. Un candidat OpenSky reste à confirmer. |
| Quelles dates AF-KLM sont couvertes ? | `python -m scripts.diagnostics.audit_bronze` | [Bilan des dates et segments](diagnostics/audit_bronze.py). |
| Y a-t-il plusieurs relevés météo pour la même date ? | `python -m scripts.diagnostics.audit_bronze_weather` | [Contrôle des dates et des clés répétées](diagnostics/audit_bronze_weather.py). |

Les trois audits Bronze lisent la base configurée par `MONGO_URI` et `MONGO_DB`. Vérifier la destination avant de les lancer. Ils ne contactent pas les fournisseurs.

## Automatisations à conserver

| Script | Qui le lance ? | Rôle |
|---|---|---|
| [daily_ingestion.sh](automation/daily_ingestion.sh) | [Cron](../infra/cron/dst_airlines.cron) | Collecter les vols AF-KLM de la veille en UTC. |
| [daily_backfill.sh](automation/daily_backfill.sh) | Cron | Rattraper jusqu’à huit jours antérieurs à la veille. Le cron utilise `--execute`. |
| [daily_weather.sh](automation/daily_weather.sh) | Cron relevé sur la VM et [Airflow météo](../infra/airflow/weather_runner.py) | Préparer le rattrapage météo. Avec `--execute`, le traitement peut appeler le fournisseur et écrire. |
| [run.sh](automation/run.sh) | Les trois lanceurs précédents et [Airflow AF-KLM](../infra/airflow/afklm_runner.py) | Choisir l’environnement, vérifier la cible et gérer le verrou de production. |
| [opensky_windows.py](automation/opensky_windows.py) | Planificateur Windows | Lire le plan par SSH. En exécution planifiée, vérifier la branche `main`, collecter et transférer les exports. |
| [register_opensky.ps1](automation/register_opensky.ps1) | Installation manuelle | Afficher la définition de la tâche. L’option `-Install` l’enregistre. [Procédure OpenSky](../docs/opensky-automation.md) |

Le fichier cron du dépôt décrit deux tâches. Le relevé du 1er janvier 2027 sur la VM inclut aussi la météo. Vérifier la planification active avant toute réinstallation.

## Diagnostics manuels qui contactent des services

Ces outils ne font pas partie du premier exercice. Le préfixe `test_` dans ce dossier ne garantit ni une simulation ni une exécution hors ligne.

| Script | Effet lors du lancement |
|---|---|
| [check_airfrance_klm.py](diagnostics/check_airfrance_klm.py) | Interroge plusieurs dates et directions AF-KLM. Chaque requête réserve du quota. |
| [check_klm_pagination.py](diagnostics/check_klm_pagination.py) | Compare les paramètres de pagination. Consomme aussi du quota. |
| [test_klm_extractor.py](diagnostics/test_klm_extractor.py) | Demande les arrivées et départs du 21 décembre 2026 à l’extracteur réel. |
| [check_opensky_auth.py](diagnostics/check_opensky_auth.py) | Demande un jeton OpenSky sans télécharger de vol. |
| [check_opensky_flights.py](diagnostics/check_opensky_flights.py) | Interroge OpenSky. L’option `--save` écrit un export. La tâche Windows importe aussi sa fonction `save`. |
| [check_connection.py](diagnostics/check_connection.py) | Vérifie MongoDB, Open-Meteo et OpenSky. Pour une simple vérification de couverture, préférer les audits Bronze. |
| [test_ingestion_tracker.py](diagnostics/test_ingestion_tracker.py) | Crée et supprime des entrées de test dans les journaux MongoDB. |
| [test_quota_manager.py](diagnostics/test_quota_manager.py) | Modifie puis nettoie des compteurs de test dans `api_usage`, sans appel fournisseur. |
| [test_ratelimit.py](diagnostics/test_ratelimit.py) | Sollicite l’authentification locale. Réserver à un environnement de test isolé. |

## Outils historiques à vérifier avant archivage

| Script | Parcours concerné | Contrôle avant retrait |
|---|---|---|
| [check_postgres.py](diagnostics/check_postgres.py) | Lit toute la table historique `gold_ml_features`. | Vérifier les usages V1. Pour 2026, utiliser le bilan Gold. |
| [kafka_consumer.py](diagnostics/kafka_consumer.py) | Écoute `live_flights_topic` en continu. | Vérifier les procédures de contrôle de la V1. |
| [kafka_producer.py](diagnostics/kafka_producer.py) | Publie deux vols fictifs sur ce même topic. | Vérifier les consommateurs sur un broker isolé. Éviter tout envoi sur un environnement partagé. |

Ces trois outils restent disponibles aux mêmes chemins. Pour le rejeu Kafka V2, suivre le [guide du consommateur V2](../pipelines/streaming/v2/README.md).
