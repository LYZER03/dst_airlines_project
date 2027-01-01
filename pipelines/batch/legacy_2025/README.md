# Pipeline historique 2025

Pour analyser CDG en 2026, suivre le [guide de prise en main](../../../docs/prise-en-main.md).

## Pourquoi les deux années donnent des résultats différents

En 2025, [Silver](transform_silver.py) retient les indicatifs commençant par `AFR` et joint la météo à l’heure d’arrivée observée. [Gold](build_gold.py) compare cette arrivée à la médiane des arrivées de même origine dans une tranche de deux heures. Si moins de 1 % des vols dépassent 15 minutes d’écart, Gold simule des retards.

En 2026, [Silver](../silver/flights.py) calcule l’écart entre l’heure réelle et l’heure prévue par AF-KLM. Les deux taux de retard ne sont donc pas directement comparables.

## Rejouer 2025 sur une copie isolée

**Sans confirmation, le traitement s’arrête avant toute connexion avec le code 2.** Pour consulter les options sans écrire, lancer `python -m pipelines.batch.legacy_2025.transform_silver --help` ou `python -m pipelines.batch.legacy_2025.build_gold --help`.

Avant de confirmer, vérifier les destinations MongoDB et PostgreSQL dans la [configuration](../../../shared/config.py). Le nom 2025 ne filtre aucune date. La confirmation vérifie le nom de la collection ou de la table, sans vérifier que la base est une copie. Ne jamais viser une base partagée.

| Ordre | Commande depuis la racine du dépôt | Effet |
|---|---|---|
| 1 | `python -m pipelines.batch.legacy_2025.transform_silver --confirm-replace silver_flights` | Lit `bronze_flights` et `bronze_weather`, prépare un lot temporaire puis remplace `silver_flights` après contrôle du volume. |
| 2 | `python -m pipelines.batch.legacy_2025.build_gold --confirm-replace gold_ml_features` | Lit `silver_flights` et remplace la table PostgreSQL `gold_ml_features` si la source contient des lignes. |

Silver refuse un lot vide ou incomplet et conserve la collection existante. Si celle-ci comporte des options ou des index personnalisés, le remplacement est bloqué. La copie de test doit pouvoir contenir les deux lots pendant la préparation.

Les anciennes commandes `pipelines.batch.transform_silver` et `pipelines.batch.build_gold` appellent ces mêmes traitements. La même confirmation est obligatoire. Si un script externe les appelle sans cette option, il s’arrêtera aussi.
