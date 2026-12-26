# Import manuel des observations OpenSky

Depuis la racine du dépôt, sur la VM, avec le venv du projet. Attendre la fin du transfert SCP. Vérifier les SHA-256 côté Windows et côté Ubuntu avant le lancement. Le simulateur affiche les empreintes calculées, sans les comparer automatiquement aux originaux.

## Simulation

```bash
python -m pipelines.batch.ingestion_opensky --date 2026-12-21
```

Le module ne contacte aucune API et la simulation ne se connecte pas à MongoDB. Il sélectionne les fichiers LFPG de la date dans ~/dst_data/opensky/incoming. Vérifier les deux directions, les empreintes et les volumes. Une direction absente ne fait pas échouer le contrôle d'un fichier valide. Les observations dont lastSeen (arrivée) ou firstSeen (départ) sort de la journée sont signalées et conservées pour analyse.

## Essai isolé

```bash
MONGO_DB=dst_airlines_test python -m pipelines.batch.ingestion_opensky --date 2026-12-21 --target-db dst_airlines_test --execute
```

Répéter pour vérifier que la deuxième exécution n'insère rien. Les fichiers restent dans incoming. Vérifier bronze_opensky, opensky_imports et ingestion_logs dans la base de test.

## Production

Après validation, utiliser dst_airlines pour les deux paramètres de base et conserver --execute. Chaque export est indépendant. En production, les fichiers validés et chargés passent dans processed, les fichiers invalides dans failed. Les trois répertoires doivent appartenir au même système de fichiers et supporter les liens physiques. Un conflit d'archive conserve le fichier entrant. En cas d'erreur MongoDB, corriger la cause et relancer. Un verrou RUNNING abandonné expire après 30 minutes.

La clé _id est une empreinte de la source, de LFPG, de la direction, de la date UTC et de la ligne brute avec clés triées. Une observation corrigée est une version distincte. Un même trajet peut donc avoir plusieurs observations. Ne pas assimiler le volume Bronze au nombre de vols uniques. opensky_imports conserve un manifeste par empreinte de fichier avec les identifiants des observations. ingestion_logs suit la dernière exécution par date et direction, avec des compteurs propres au fichier traité. Une relance vérifie les lignes même après SUCCESS. Aucun remplacement de bronze_flights.
