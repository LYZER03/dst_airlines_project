# Essai en équipe · du vol au résultat

L’objectif est de pouvoir expliquer un résultat à un collègue et de retrouver le contrôle qui le prouve. Compter environ 15 minutes par personne. Chacun fait le cas commun puis **un seul exercice**, celui qui correspond à son travail.

Partir du [README](../README.md) et utiliser le [guide de prise en main](prise-en-main.md) sans aide de l’auteur. Si une consigne bloque, noter où et pourquoi avant de demander de l’aide. Une difficulté d’installation est un retour utile.

## 1. Pourquoi le tableau affiche-t-il 50 % ?

Ouvrir un terminal à la racine du dépôt, là où se trouvent les dossiers `scripts` et `tests`. Avec Python 3.11 ou 3.12, lancer la commande complète, y compris `--demo`.

```sh
python -m scripts.gold --demo
```

Le bandeau doit indiquer **EXEMPLE FICTIF**. Aucun compte, tunnel, service ou fichier `.env` n’est nécessaire. Une demande de mot de passe indique que vous avez quitté l’exercice.

1. Relever les nombres de mouvements et de lignes ML. Quel identifiant explique l’écart ?
2. Expliquer le dénominateur du taux. Que deviendrait le taux si le seul vol en retard arrivait avec exactement 15 minutes de retard ?
3. Retrouver la règle dans le code en partant du guide. Noter le nom du fichier.

## 2. Choisir son exercice

Lire la question, proposer une réponse, puis ouvrir le test lié. Un test met en scène un exemple et vérifie le résultat attendu. Le mot `assert` introduit une vérification. Un test peut réussir précisément parce qu’une donnée incorrecte a été refusée.

| Rôle | Situation à expliquer | Contrôle à retrouver |
|---|---|---|
| Bronze | Les arrivées sont complètes. Le journal des départs indique encore `RUNNING`. Peut-on préparer la journée ? | [test_incomplete_af](../tests/silver/test_silver_movements.py) |
| OpenSky | Le téléchargement a réussi, mais le transfert a échoué. À la reprise, combien d’appels au fournisseur et de tentatives de transfert compte-t-on au total ? | [test_retry_transfer_without_api](../tests/bronze/test_opensky_sync.py) |
| Silver | Deux mouvements ont échangé leurs identifiants Bronze. Les volumes sont identiques. Comment détecter l’erreur ? | [test_swapped_ids_with_unchanged_counts](../tests/silver/test_silver_reference.py) |
| Gold | On attend une ligne ML et on en trouve une. Pourtant le contrôle échoue. Quels mouvements faut-il comparer ? | [test_same_total_wrong_movements](../tests/gold/test_gold_command.py) |
| ML | On demande un entraînement mais le diagnostic signale un jeu d’apprentissage vide. Quelles étapes sont bloquées ? | [test_failed_diagnostic_blocks_training](../tests/ml/test_ml_v2_pipeline.py) |
| API et interface | Un vol est prévu le 1er juillet à 00 h 15 en UTC+2. Quelle est l’heure UTC de la décision à H−60 ? Quel mois le modèle reçoit-il ? | [test_gold_contract_midnight](../tests/api/test_api_v2_schemas.py) |
| Airflow | Le traitement Gold se termine sans produire de lignes. Quel mode vérifier avant de conclure à une panne ? | [test_default](../tests/airflow/test_airflow_gold.py) |
| Kafka | Un événement identique revient avec le même identifiant d’archive. Combien de lignes sont ajoutées au deuxième passage ? | [test_insert_and_duplicate](../tests/kafka/test_streaming_v2_storage.py) |

### Exécuter le contrôle

Avec un environnement de développement déjà activé, passer directement aux commandes. L’environnement minimal pour consulter Gold suffit au cas commun, mais il ne contient pas forcément `pytest`.

<details>
<summary>Première installation des tests sous Windows</summary>

Vérifier que `python --version` indique Python 3.11 ou 3.12. Depuis la racine du dépôt, ces commandes créent un environnement séparé et installent les [dépendances de développement](../requirements/dev.txt). Seule l’installation des paquets demande un accès au réseau.

```powershell
python -m venv .venv-s5
.\.venv-s5\Scripts\python.exe -m pip install -r requirements/dev.txt
.\.venv-s5\Scripts\Activate.ps1
```

Aux sessions suivantes, seule la dernière ligne est nécessaire. Si PowerShell bloque l’activation, remplacer `python` au début du test par `.\.venv-s5\Scripts\python.exe`.

</details>

Copier uniquement la ligne de son rôle. Les commandes suivent l’ordre du tableau. Elles utilisent des données fictives et des services simulés. Les tests OpenSky utilisent un répertoire temporaire.

```sh
python -m pytest -q tests/silver/test_silver_movements.py::test_incomplete_af
python -m pytest -q tests/bronze/test_opensky_sync.py::test_retry_transfer_without_api
python -m pytest -q tests/silver/test_silver_reference.py::test_swapped_ids_with_unchanged_counts
python -m pytest -q tests/gold/test_gold_command.py::test_same_total_wrong_movements
python -m pytest -q tests/ml/test_ml_v2_pipeline.py::test_failed_diagnostic_blocks_training
python -m pytest -q tests/api/test_api_v2_schemas.py::test_gold_contract_midnight
python -m pytest -q tests/airflow/test_airflow_gold.py::test_default
python -m pytest -q tests/kafka/test_streaming_v2_storage.py::test_insert_and_duplicate
```

Attendu pour Bronze, `4 passed` car quatre anomalies sont simulées. Les autres commandes doivent chacune afficher `1 passed`.

Si un module manque, noter son nom et vérifier l’environnement actif avec `python -m pip --version`. On peut continuer la lecture sans installer, en indiquant que le contrôle reste à exécuter.

## 3. Comparer sa réponse

<details>
<summary>Afficher le corrigé après le premier essai</summary>

**Cas commun.** Sur trois mouvements, le vol annulé (`movement_id=3`) reste dans l’historique mais n’a pas de retard mesurable. Deux mouvements sont éligibles. Un seul dépasse 15 minutes, soit 1 sur 2. À exactement 15 minutes, le taux passerait à 0 sur 2. La [règle Silver](../pipelines/batch/silver/flights.py) utilise `delay > 15`.

| Rôle | Réponse et emplacement de la règle |
|---|---|
| Bronze | [checked_schedules](../pipelines/batch/silver/transform_silver.py) exige un journal `SUCCESS` et un volume concordant pour chaque sens. Les départs en cours bloquent la journée. |
| OpenSky | [sync](../scripts/automation/opensky_windows.py) réutilise l’export local unique. Un téléchargement et deux tentatives de transfert. |
| Silver | [validate](../pipelines/batch/silver/quality.py) compare les identités complètes, dont le lien vers Bronze. L’inversion provoque une erreur. |
| Gold | Le [bilan](../scripts/gold.py) relie les tables par `movement_id`. Le mouvement 1 est éligible mais absent du ML. Le mouvement 2 est exclu mais présent. |
| ML | [run](../ml/v2/train_model.py) s’arrête avant la sélection et l’évaluation finale. Vérifier les dates et les effectifs du diagnostic avant toute relance. |
| API et interface | Le départ ou l’arrivée prévue correspond au 30 juin à 22 h 15 UTC. La décision a lieu à 21 h 15 UTC. Le [contrat V2](../shared/api_v2.py) fournit au modèle le mois 6 de l’horaire prévu en UTC. |
| Airflow | Le [mode par défaut](../infra/airflow/guides/GOLD.md) est `simulate`. Le plan est journalisé sans démarrer le traitement de chargement. |
| Kafka | [Le stockage V2](../pipelines/streaming/v2/storage.py) compare la clé de l’événement et l’archive. Zéro ajout si le contenu est identique. Un contenu différent déclenche un conflit. |

</details>

## 4. Noter le premier blocage

Copier cette fiche dans les notes de l’équipe pour chaque essai. Ne pas inclure de mot de passe, de jeton ou de fichier de configuration.

| À renseigner | Réponse |
|---|---|
| Date, version du dépôt, rôle | |
| Entrée et règle appliquée, avec mes mots | |
| Résultat prévu puis obtenu | |
| Fichier ou test retrouvé et preuve observée | |
| Première difficulté, étape exacte et aide reçue | |
| Phrase ou commande à améliorer | |
| Bilan du premier essai | Autonome / Avec aide / Bloqué / Non essayé |
| Après correction, date et résultat du nouvel essai | |

**Critère de réussite.** La personne retrouve son point d’entrée, explique l’entrée, la règle et la sortie, puis exécute et interprète son contrôle sans aide. Conserver le premier retour même après correction. Refaire uniquement l’étape bloquante et vérifier que le guide suffit désormais.
