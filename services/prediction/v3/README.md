# Démonstration rétrospective CDG 2026

Le service indépendant charge le couple Random Forest V3 et HistGradientBoosting V3.1 du run MLflow figé. Il vérifie l’empreinte de reports/selection.json puis les deux fichiers Joblib en mémoire avant désérialisation. Les chemins d’origine du manifeste ne sont jamais ouverts. Le service ne consulte aucune base. Le démarrage par défaut de l’image reste en V2.

## Lancement sur la VM depuis la racine du dépôt

Le compte du conteneur doit pouvoir lire les artefacts et le secret JWT de démonstration. Utiliser le répertoire des artefacts du run, qui contient models et reports. Le projet Compose est séparé de P8.

```bash
export DST_UID="$(id -u)" DST_GID="$(id -g)"
export DST_SECRET_DIR=/home/ubuntu/dst_secrets/p8
export DST_ML_V3_ARCHIVE=/home/ubuntu/dst_data/ml/final_v3_2026/artifacts/17c9c9c5550046d28f4965beadafb4f3/artifacts
docker compose -f compose.prediction-v3.yml config --quiet
docker compose -f compose.prediction-v3.yml up --build -d --wait
curl -fsS http://127.0.0.1:18003/health
```

## Vérification fonctionnelle

GET /v3/model/info et POST /v3/predict exigent un jeton Bearer du backend P8. Sans jeton, vérifier le refus. Avec un jeton valide, vérifier que le mode vaut retrospective et le seuil 0.3006753986198255. Exemple de corps JSON pour POST /v3/predict sur le port local 18003.

```json
{
  "direction": "arrival",
  "departure_airport": "JFK",
  "arrival_airport": "CDG",
  "scheduled_utc": "2026-12-07T14:00:00Z",
  "decision_utc": "2026-12-07T13:00:00Z"
}
```

La décision doit précéder de 60 minutes l’horaire prévu. Les champs historiques V2 sont refusés. L’aéroport opposé à CDG peut être null. Les heures sont converties en UTC. L’alerte indique un risque de retard de plus de 15 minutes atteignant le seuil. La durée médiane est indépendante et signée. Une valeur négative indique une avance. Cette évaluation rétrospective ne démontre pas la disponibilité des données en temps réel.

Pour arrêter uniquement la démonstration, utiliser `docker compose -f compose.prediction-v3.yml down` dans le même environnement.
