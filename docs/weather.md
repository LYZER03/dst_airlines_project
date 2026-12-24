# Open-Meteo CDG — étape 18

Une journée d'archives UTC par exécution. Le profil archive_v2 inclut cloud_cover et exclut visibility. Les archives ne représentent pas les prévisions disponibles à l'heure de décision.

## Contrôle hors ligne

Depuis la racine, dans un environnement Python 3.11 ou 3.12 avec requirements/dev.txt installé.

```bash
python -m pytest -q tests/test_weather_pipeline.py
python -m pipelines.batch.ingestion_weather --date 2026-06-26
```

Sans --execute, seule la date est validée. Les tests simulent MongoDB et HTTP. Ne pas changer de branche sur une VM avec des modifications locales. Utiliser une copie séparée, sans importer de .env de production.

## Essai réel après accord

Dans un environnement isolé, vérifier MONGO_URI et MONGO_DB. Sur une copie de test, ajouter --execute à la commande ci-dessus pour appeler Open-Meteo et écrire dans la base sélectionnée. Relancer la même commande pour vérifier SKIPPED et le nombre de documents. Ajouter --force à --execute pour refaire la requête même après un succès. Deux nouvelles tentatives HTTP au maximum sur les erreurs transitoires prises en charge.

- Le premier lancement réel crée l'index unique partiel unique_weather_profile sur la source, la date, les coordonnées demandées et collection_profile. Les documents historiques sans profil restent hors index.
- Le tracker utilise source=open-meteo, airport=CDG et direction=weather:archive_v2. Les statistiques de vols doivent filtrer la source airfrance_klm.
- INSERTED conserve la première réponse. UNCHANGED ignore le temps de génération du fournisseur. VARIANT préserve la réponse distincte dans bronze_weather_variants avec original_id et identifiant déterministe. Le suivi indique SUCCESS pour une variante sauvegardée. Les compteurs du tracker décrivent uniquement bronze_weather.
- Une série entièrement nulle, incomplète ou sans unité exploitable provoque FAILED. Les valeurs partiellement nulles sont signalées et conservées. Aucune imputation.
- Ce module ne planifie aucune collecte et ne modifie ni cron ni Airflow. Le backfill à partir des journées distinctes de bronze_schedules relève de l'étape 19.
