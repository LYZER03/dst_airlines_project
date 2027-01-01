# Silver vers Gold 2026

Le DAG dst_gold_cdg est manuel, en pause à la création, sans relance automatique.
Aucun déclenchement par le DAG Silver. Attendre la clôture P0 et les validations
P1 et P2 sur copies isolées avant d’autoriser le chargement via Airflow.

| DST_GOLD_MODE | Action |
| --- | --- |
| simulate (défaut) | Journaliser le plan sans accès aux fichiers métier, aux bases ou au venv |
| validate-test | Lire le bilan P1 et la copie MongoDB, construire et valider Gold sans PostgreSQL |
| execute-test | Refaire les contrôles et charger uniquement dst_gold_test en transaction |

## Configuration du worker pour les modes de test

- DST_ENV=test et DST_PRODUCTION_ENABLED absent ou à zéro.
- DST_PROJECT_ROOT absolu sur le worker Linux, avec .venv métier et dépendances P2.
- DST_SILVER_REFERENCE pointant vers le bilan JSON P1 validé, en chemin absolu.
- DST_GOLD_HORIZON_MINUTES entier positif ou nul, sans valeur implicite.
- DST_GOLD_HISTORY_CUTOFF facultatif, au format ISO avec fuseau. Sans coupure,
  l’historique évolue selon les informations disponibles à chaque décision.
  Le délai simulé est désactivé.
- En écriture uniquement, port local DST_GOLD_TEST_PORT explicite, schéma
  dst_gold déjà installé dans dst_gold_test et authentification libpq par
  PGUSER et fichier de mots de passe local protégé. Ne pas inscrire de secret
  dans le DAG ou les arguments.

## Contrôles et limites

Maintenir la copie dst_silver_test sur 127.0.0.1 port 27018 figée pendant les
lectures. Ne pas lancer Silver en parallèle. Le bilan relu doit correspondre
aux dates et volumes des deux directions. Ce contrôle ne prouve pas l’identité
de chaque valeur à volume constant. La fraîcheur de la copie reste à vérifier.

Le pipeline P2 traite toutes les dates ensemble pour calculer les historiques
et agrégats. Comparer les volumes et le rapport qualité en validation avant
d’autoriser séparément le mode écriture. Une erreur de contrôle ou de chargement
fait échouer la tâche. Aucune suppression de ligne ou création de schéma
n’est demandée par le DAG.
