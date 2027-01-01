# Pipeline historique 2025

Pour analyser CDG en 2026, suivre le [guide de prise en main](../../../docs/prise-en-main.md).

## Pourquoi les deux années donnent des résultats différents

En 2025, [Silver](transform_silver.py) retient les indicatifs commençant par `AFR` et joint la météo à l’heure d’arrivée observée. [Gold](build_gold.py) compare cette arrivée à la médiane des arrivées de même origine dans une tranche de deux heures. Si moins de 1 % des vols dépassent 15 minutes d’écart, Gold simule des retards.

En 2026, [Silver](../silver/flights.py) calcule l’écart entre l’heure réelle et l’heure prévue par AF-KLM. Les deux taux de retard ne sont donc pas directement comparables.

## Rejouer 2025 sur une copie isolée

**Ces commandes écrivent dès leur lancement.** Le nom du dossier ne limite ni les dates lues ni la base ciblée. Vérifier les destinations MongoDB et PostgreSQL dans la [configuration](../../../shared/config.py) avant toute exécution. Ne pas utiliser les bases partagées de l’équipe.

| Ordre | Commande depuis la racine du dépôt | Effet |
|---|---|---|
| 1 | `python -m pipelines.batch.legacy_2025.transform_silver` | Lit `bronze_flights` et `bronze_weather`, vide `silver_flights` puis insère les lignes retenues. |
| 2 | `python -m pipelines.batch.legacy_2025.build_gold` | Lit `silver_flights` et remplace la table PostgreSQL `gold_ml_features` si la source contient des lignes. |

Les anciennes commandes `pipelines.batch.transform_silver` et `pipelines.batch.build_gold` appellent ces mêmes traitements. Leur avertissement ne suspend pas l’exécution.
