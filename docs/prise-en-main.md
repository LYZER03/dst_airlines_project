# Par où commencer ?

**Pourquoi un vol visible dans l’historique peut-il manquer dans les données d’apprentissage ?**
Suivez une arrivée à Paris-CDG. Les deux premières sections se lisent sans installation.

## 1. Suivre une arrivée

Un **mouvement** est une arrivée ou un départ. Le [cas fictif AF756](../tests/silver/test_silver_movements.py)
arrive à 08 h 33 au lieu de 07 h 10. Les deux heures sont dans le même fuseau.

| Étape | Que devient AF756 ? | Où regarder ? |
|---|---|---|
| Bronze · conserver | MongoDB garde les horaires reçus d’AF-KLM dans `bronze_schedules`. | [Collecte](../pipelines/batch/ingestion_bronze.py) |
| Silver · vérifier | Le code choisit le segment CDG puis calcule 83 minutes de retard. La météo et les observations OpenSky enrichissent le mouvement. | [Règles de vol](../pipelines/batch/silver/flights.py) et [assemblage](../pipelines/batch/silver/transform_silver.py) |
| Gold · préparer | PostgreSQL conserve le mouvement dans `gold_movements`. Comme il est éligible, il figure aussi dans `gold_ml_features_v2`. | [Sélection](../pipelines/batch/gold/features.py) et [tables](../pipelines/batch/gold/schema.sql) |

Modifiez mentalement une seule information à la fois.

| Situation | Retard observé | Classe réelle | Ligne pour le modèle |
|---|---:|---|---|
| Arrivée à 08 h 33 | 83 min | 1 | Oui |
| Arrivée à 07 h 25 | 15 min | 0 | Oui |
| Vol annulé | Inconnu | `NULL` | Non, motif `cancelled` |

Le seuil est **strictement supérieur à 15 minutes**. La classe 0 indique un retard de 15 minutes ou moins, y compris une avance. Une annulation reste visible dans l’historique. Lui attribuer 0 reviendrait à apprendre au modèle qu’un vol annulé est arrivé à l’heure.

## 2. Trouver son point d’entrée

| Je travaille sur… | Premier fichier | Vérification à faire |
|---|---|---|
| La collecte | [Ingestion AF-KLM](../pipelines/batch/ingestion_bronze.py) | Retrouver la date et le sens du mouvement. Une arrivée et un départ se contrôlent séparément. |
| Le nettoyage | [Fonction `classify`](../pipelines/batch/silver/flights.py) | Trouver le motif `missing_times` quand une heure manque sur un segment valide sans autre anomalie. |
| Les indicateurs | [Agrégations Gold](../pipelines/batch/gold/aggregations.py) | Vérifier que le taux de retard journalier utilise les mouvements éligibles comme dénominateur. |
| Le modèle | [Guide ML](../ml/README.md) et [lecture des données](../ml/v2/extract.py) | Relever la période, la version des variables et l’horizon dans les résultats de l’expérience MLflow. Comparer les modèles à périmètre identique. |
| L’API ou l’interface | [Client web](../apps/web/lib/api.ts) et [routes V2](../services/prediction/v2/routes.py) | Suivre `GET /v2/model/info` puis `POST /v2/predict`. En cas de 422, comparer l’écart entre décision et horaire prévu à `horizon_minutes`. |
| Airflow | [Modes du traitement Gold](../infra/airflow/guides/GOLD.md) | Identifier le mode dans le journal. En mode `simulate`, aucune ligne Gold n’est chargée. |
| Kafka | [Test de rejeu](../tests/kafka/test_streaming_v2_storage.py) | Lire `test_insert_and_duplicate`. Le second passage du même événement doit être reconnu comme doublon. |

**Choisir la version.** Pour cet exercice, suivre **V2, CDG 2026**. La [carte](../apps/web/README.md) simule des vols. La page `/historique` consulte Gold via les [API V2](../apps/web/API.md).
Pour 2026, ouvrir les dossiers [silver/](../pipelines/batch/silver/) et [gold/](../pipelines/batch/gold/). Le [pipeline historique 2025](../pipelines/batch/legacy_2025/README.md) estime le retard différemment. Les commandes 2025 et leurs raccourcis exigent une confirmation avant de remplacer les données. Pour choisir un modèle, consulter le [guide des versions ML](../ml/README.md).
La [V3 rétrospective](../services/prediction/v3/README.md) utilise un lot distinct. Elle reste hors de cet exercice.

## 3. Vérifier une règle sans accéder aux bases

Depuis la racine du dépôt, avec Python 3.11 ou 3.12 et `pytest` installé, lancer les tests Gold sur données fictives. Cet exercice ne demande ni Docker, ni clé API, ni fichier de configuration.

```sh
python -m pytest -q tests/gold/test_gold_features.py
```

Les dix tests doivent réussir (`10 passed`). Ouvrir [test_history_and_threshold](../tests/gold/test_gold_features.py) et retrouver les deux cas limites. Le mouvement `a` a 15 minutes de retard et vaut 0. Le mouvement `b` a 16 minutes de retard et vaut 1.

Si Python ne trouve pas `pytest`, vérifier l’environnement actif et les [dépendances de développement](../requirements/dev.txt). Sans environnement Python, lire les exemples du [test Silver](../tests/silver/test_silver_movements.py) et comparer les résultats au tableau de la section 1.

## 4. Consulter Gold sans écrire de SQL

Depuis la racine du dépôt, essayer les trois situations du tableau avec Python 3.11 ou 3.12. Cette commande fonctionne sans serveur et sans paquet à installer.

```sh
python -m scripts.gold --demo
```

Le bilan fictif donne 3 mouvements, 2 lignes ML et 1 annulation (`movement_id=3`). Un seul des deux mouvements éligibles dépasse 15 minutes. Le taux vaut donc 50 %.

### Lire le lot de test

La [commande Gold](../scripts/gold.py) utilise uniquement le pilote PostgreSQL. Dans un environnement Python 3.11 ou 3.12 activé, installer une fois le pilote avec `python -m pip install psycopg2-binary`.

Si la base est sur la VM, vérifier le port publié avec `docker port dst_postgres_test 5432/tcp` sur la VM. Si le résultat est `127.0.0.1:5433`, ouvrir ce tunnel depuis le PC et laisser le terminal ouvert. Pour un autre port distant, remplacer uniquement le dernier `5433`.

```sh
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:15433:127.0.0.1:5433 dst-airlines
```

Dans un second terminal PowerShell, depuis la racine du dépôt, lancer le [raccourci Windows](../scripts/gold.ps1). Il utilise le Python de `.venv`, le port local 15433 et le compte de lecture `dst_team_reader`. Le tunnel historique vers `dst_db` ne convient pas.

```powershell
.\scripts\gold.ps1
```

Par défaut, saisir le mot de passe à chaque consultation. Sur un PC individuel, l’option `-Enregistrer` permet de le conserver après un contrôle réussi. Windows le chiffre pour ce compte sur ce PC dans `%LOCALAPPDATA%\DST-Airlines\dst_team_reader.dpapi`. Relancer avec cette option pour le remplacer, ou supprimer ce fichier pour revenir à la saisie manuelle. Ne jamais le partager. Le tunnel doit rester ouvert.

Avec un environnement Python activé et une connexion déjà configurée (`DST_GOLD_TEST_PORT`, `PGUSER` et fichier de mots de passe PostgreSQL adapté au port local), utiliser directement la commande suivante.

```sh
python -m scripts.gold
```

Le bilan lit les deux tables de `dst_gold_test` dans une même transaction en lecture seule. Les dates indiquent les bornes du lot, sans garantir que tous les jours sont présents. Chaque motif donne un exemple de `movement_id`.

| Résultat | Que faire ? |
|---|---|
| Contrôle réussi (code 0) | Vérifier que le lot correspond à la période étudiée. |
| Lot vide ou anomalie (code 1) | Vérifier les mouvements éligibles absents du ML et les exclus présents à tort. Les deux erreurs peuvent se compenser dans les totaux. |
| Lecture impossible (code 2) | Vérifier les dépendances, le port et les droits de lecture sur les deux tables. Utiliser `--demo` pour poursuivre l’exercice hors ligne. |

### Vérifier le détail en SQL

Exercice facultatif avec un accès en lecture à PostgreSQL, base de test `dst_gold_test` déjà chargée.
Sur le lot historique du livrable 4, **30 449 mouvements − 1 268 exclusions = 29 181 lignes ML**.
Sur un autre lot, vérifier la cohérence des lignes plutôt que ces chiffres.

```sql
SELECT COUNT(*) AS mouvements,
       COUNT(*) FILTER (WHERE NOT m.is_eligible) AS exclus,
       COUNT(f.movement_id) AS lignes_ml,
       COUNT(*) FILTER (WHERE m.is_eligible <> (f.movement_id IS NOT NULL)) AS anomalies
FROM dst_gold.gold_movements AS m
LEFT JOIN dst_gold.gold_ml_features_v2 AS f USING (movement_id);
```

Sur un lot complet et non vide, on attend `anomalies = 0`. Cette colonne compte les mouvements éligibles absents du ML et les exclus présents à tort. Si le total est nul, vérifier la base et le lot sélectionnés.

```sql
SELECT m.bronze_id, m.movement_id, m.flight_number,
       m.exclusion_reason, f.movement_id AS presence_ml
FROM dst_gold.gold_movements AS m
LEFT JOIN dst_gold.gold_ml_features_v2 AS f USING (movement_id)
WHERE NOT m.is_eligible
ORDER BY m.movement_id
LIMIT 1;
```

La jointure `LEFT JOIN` conserve le mouvement même sans ligne ML. Si le lot contient des exclusions, on attend un motif et `presence_ml = NULL`.
Pour remonter à la source, chercher `bronze_id` dans `silver_movements`, puis le même identifiant dans `bronze_schedules._id` en respectant son type MongoDB. Le [chargement Gold](../pipelines/batch/gold/load.py) associe cet identifiant à `movement_id` dans PostgreSQL.

### Si Bronze et Silver ne correspondent pas

L’[export de référence Silver](../pipelines/batch/silver/export_reference.py) et la [publication Gold](../pipelines/batch/gold/publish_2026.py) utilisent le même contrôle quotidien, [`read_verified_day`](../pipelines/batch/silver/transform_silver.py).

1. Si le message mentionne le journal AF-KLM, comparer le nombre de documents Bronze au champ `stored_records` du journal `SUCCESS` pour la date et le sens concernés.
2. Si les volumes concordent mais que les identités diffèrent, vérifier le lien entre `bronze_id` et `_id`. Deux identifiants inversés suffisent à bloquer le traitement. Le [test avec identifiants inversés](../tests/silver/test_silver_reference.py) reproduit ce cas sans base réelle.

Une exclusion du ML est différente. Le mouvement est bien présent dans Silver et son motif reste consultable dans Gold.

## 5. Avant de lancer une commande

| Action | Exemple | Effet |
|---|---|---|
| Lecture | Les deux requêtes `SELECT` ci-dessus | Consulte les données existantes. |
| Simulation | [Airflow Gold](../infra/airflow/guides/GOLD.md) en mode `simulate` | Affiche le plan sans lire les données métier. |
| Écriture locale | [Export Silver](../pipelines/batch/silver/export_reference.py) avec `--output` | Crée un fichier de contrôle. |
| Écriture en base | [Construction Gold](../pipelines/batch/gold/build_gold.py) avec `--execute-test` | Charge la base de test et peut remplacer des variables existantes. |

Si un contrôle échoue, relever le lot, la date, le sens, l’identifiant, le résultat attendu et le résultat obtenu. Partager ces éléments sans jeton ni mot de passe avant de relancer une collecte.

### Glossaire

- **Éligible** signifie que le mouvement respecte les règles de sélection pour l’apprentissage.
- **Variable** désigne une information fournie au modèle, par exemple l’heure prévue.
- **Cible** désigne le résultat réel que le modèle apprend à prévoir, par exemple la classe de retard.
- **Horizon H−60** situe la décision 60 minutes avant l’heure prévue.
- **API** désigne le service que l’interface interroge pour obtenir des données ou une prédiction.
- **DAG** désigne les tâches organisées dans Airflow et leurs dépendances.
- **MLflow** conserve les paramètres, mesures et fichiers associés aux expériences suivies.
