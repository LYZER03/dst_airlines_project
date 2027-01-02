# DST Airlines

**Première visite ?** [Par où commencer ?](docs/prise-en-main.md) Suivez un vol de CDG,
retrouvez les fichiers de votre rôle et vérifiez une exclusion sans relancer la collecte.

**Essai en équipe** · [Choisir un exercice et noter les blocages](docs/validation-equipe.md).
Le premier exercice fonctionne avec Python seul, sans accès à la VM.

**Consulter Gold** avec `python -m scripts.gold` sur la base de test configurée ou
`python -m scripts.gold --demo` pour essayer hors ligne avec trois mouvements fictifs.

[Quel script utiliser ?](scripts/README.md) Retrouver les audits en lecture seule, les tâches planifiées et les diagnostics qui consomment du quota ou écrivent des données.

DST Airlines analyse les retards à Paris-CDG. La carte Next.js simule 18 vols européens.
La page `/historique` consulte les données Gold 2026 via les API V2 authentifiées.
Pour connecter le site aux API, suivre le [guide de routage](apps/web/API.md).

Le tableau de bord Dash utilise encore la table historique `gold_ml_features` ou des données de démonstration.
Le [guide ML](ml/README.md) distingue ce parcours des modèles V2 suivis dans MLflow.

**Sur la VM** · [Vérifier les services et diagnostiquer une panne](docs/maintenance-vm.md)
avec les commandes de l’équipe, sans redémarrage.

## Lancer la carte

Avec Node.js 22.18 ou supérieur, depuis la racine du dépôt, ouvrir un terminal dédié.

```sh
cd apps/web
npm ci
npm run dev
```

Ouvrir [localhost:3000](http://localhost:3000). Aucune base ni clé API n’est nécessaire. Le [guide Next.js](apps/web/README.md) décrit les tests et l’export statique. La simulation reste locale au navigateur. Pour afficher les vols réels, il faudra fournir notamment des coordonnées, un cap et un horaire d’arrivée en plus des scores du backend.

## Où modifier le projet ?

Pour suivre la météo, ouvrez [la commande de collecte](pipelines/batch/ingestion_weather.py), puis [la lecture de la source](pipelines/batch/bronze/open_meteo.py) et [l’enregistrement dans MongoDB](pipelines/batch/bronze/weather_loader.py). Le [test météo](tests/bronze/test_weather_pipeline.py) montre le résultat attendu.

| Domaine | Code à ouvrir | Tests associés |
|---|---|---|
| Bronze · collecte | [Ingestion AF-KLM](pipelines/batch/ingestion_bronze.py) et [modules Bronze](pipelines/batch/bronze) | [tests/bronze](tests/bronze) |
| Silver · nettoyage et rapprochement | [pipelines/batch/silver](pipelines/batch/silver) | [tests/silver](tests/silver) |
| Gold · indicateurs et variables | [pipelines/batch/gold](pipelines/batch/gold) | [tests/gold](tests/gold) |
| Modèles et MLflow | [ml](ml/README.md) | [tests/ml](tests/ml) |
| API | [Backend](services/backend) et [prédiction](services/prediction) | [tests/api](tests/api) |
| Airflow · orchestration | [infra/airflow](infra/airflow) | [tests/airflow](tests/airflow) |
| Kafka · rejeu des événements | [pipelines/streaming/v2](pipelines/streaming/v2) | [tests/kafka](tests/kafka) |
| Fonctionnement entre composants | [Dash](apps/dashboard), [configuration commune](shared/config.py) et [scripts](scripts/README.md) | [tests/integration](tests/integration) |
| Interface Next.js | [apps/web](apps/web) | [apps/web/tests](apps/web/tests) |

Depuis la racine, lancer par exemple `python -m pytest -q tests/gold` pour contrôler Gold ou `python -m pytest -q` pour tous les tests Python. [pyproject.toml](pyproject.toml) regroupe les réglages de Pytest et Ruff. Pour le web, suivre le [guide Next.js](apps/web/README.md).

## Préparer Python et les données

Depuis la racine, créer un environnement Python 3.11 ou 3.12. Sous Windows PowerShell, utiliser `.venv\Scripts\Activate.ps1` pour l’activer et `Copy-Item .env.example .env` pour créer la configuration si elle n’existe pas.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
```

- Pour Dash seul, lancer `python -m apps.dashboard.main` puis ouvrir [localhost:8050](http://localhost:8050). Sans données Gold accessibles, Dash génère des exemples. Sans classifieur, il utilise une heuristique.
- Renseigner PG_PASSWORD puis lancer `docker compose up -d --wait` pour MongoDB et PostgreSQL. Le profil `streaming` ajoute Kafka en mode KRaft. [Jupyter et export Parquet sur le PC](infra/README.md#poste-windows-et-accès-par-ssh). Sur une VM existante, [vérifier les volumes et les profils actifs](infra/README.md) avant tout démarrage.
- Pour le backend, générer JWT_SECRET avec `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Définir DST_ADMIN_PASSWORD et DST_AGENT_PASSWORD pour les comptes de démonstration admin@dst.com et agent@dst.com. Utiliser au moins huit caractères avec majuscule, minuscule et chiffre. Renouveler les anciens secrets publiés. Ne jamais versionner .env.

## Lancer les API

Exécuter chaque commande dans son propre terminal depuis la racine, environnement Python activé.

```sh
python -m uvicorn services.prediction.main:app --port 8000
python -m uvicorn services.backend.main:app --port 8001
```

- [Documentation des prédictions](http://localhost:8000/docs) — sans ml/models/xgb_classifier.pkl, GET /health indique degraded et POST /predict est indisponible.
- [Documentation du backend](http://localhost:8001/docs) — POST /login fournit le jeton Bearer. Pour les prédictions en direct dans Dash, renseigner BACKEND_TOKEN puis redémarrer Dash. En cas d’échec, Dash tente une lecture PostgreSQL directe.
- Construire uniquement l’image du backend avec `docker build -f services/backend/Dockerfile -t dst-backend .`. Dans un conteneur, adapter PG_HOST et MONGO_HOST au réseau utilisé.

## Pipeline 2026 sur bases de test

Les [sept DAG Airflow](infra/airflow/README.md) sont définis dans `infra/airflow/dags/`.
Pour le rejeu Kafka, consulter les [consignes de test](pipelines/streaming/v2/README.md).

Après validation de P0 et de Silver, utiliser une copie complète et stable sur
`127.0.0.1:27018`, base `dst_silver_test`. Les jours de 2026 présents dans Bronze
et Silver doivent correspondre. L'export lit les volumes dans Bronze, vérifie les
journaux et les identités Silver, puis crée un nouveau fichier sans écrasement.
Le module d'export doit être présent sur la branche utilisée pour cette étape.
Conserver ce fichier hors du dépôt.

Exemple PowerShell avec un horizon illustratif de 60 minutes. Exécuter la première
commande depuis le worktree Silver et la seconde depuis le worktree Gold.

```powershell
python -m pipelines.batch.silver.export_reference --output "$HOME\bilan-p1.json"
python -m pipelines.batch.gold.build_gold --bilan-p1 "$HOME\bilan-p1.json" --horizon-minutes 60
```

La commande Gold lit MongoDB et affiche un bilan sans contacter PostgreSQL.
En mode strict, les résultats ne participent aux historiques qu'après l'heure
prévue, l'événement réel et le traitement Silver. Après une reprise historique,
`with_history` peut être nul. Pour une analyse de sensibilité, ajouter par exemple
`--simulated-lag-minutes 30`. Le résultat est alors supposé connu 30 minutes après
l'événement réel, jamais avant l'heure prévue. Ce délai hypothétique est inscrit
dans le bilan et la version des variables. Il ne prouve aucune disponibilité réelle.
Les horaires finaux peuvent eux-mêmes avoir été révisés. Pour figer les historiques,
utiliser `--history-cutoff` avec un instant ISO comportant un fuseau.

Réserver `--execute-test` aux essais autorisés sur `dst_gold_test` après installation
de `pipelines/batch/gold/schema.sql`, configuration du port local `DST_GOLD_TEST_PORT`
et authentification libpq. Charger le périmètre complet. Les modes strict et simulé
partagent les mêmes clés ML et un nouveau chargement remplace les variables précédentes.

## Pipeline historique 2025

Les [traitements historiques 2025](pipelines/batch/legacy_2025/README.md) exigent
`--confirm-replace` suivi du nom de la cible. Sans confirmation, ils s’arrêtent avant
toute connexion. Utiliser uniquement une copie isolée pour reconstruire les données.
Pour consulter les données CDG 2026, utiliser `python -m scripts.gold`.

Pour simuler le modèle historique sur les données déjà disponibles, lancer

```sh
python -m ml.train_model --demo
```

Consulter les [instructions ML](ml/README.md). La simulation ne modifie aucun modèle servi. Avec Kafka, Gold et le modèle disponibles, exécuter dans deux terminaux distincts les commandes suivantes.

```sh
python -m pipelines.streaming.consumer
python -m pipelines.streaming.producer
```

Le producteur combine des vols historiques et la météo Open-Meteo. Le consommateur appelle POST /predict et écrit les résultats dans PostgreSQL, table live_predictions.

## Vérifier la structure

```sh
python -m compileall -q apps/dashboard services pipelines ml scripts shared tests
python -m unittest discover -s tests
cd apps/web
npm test
npm run typecheck
npm run build
```

## Contrôles hors ligne

Avec Python 3.11 ou 3.12, depuis la racine du dépôt, utiliser un environnement virtuel dédié.

```sh
python -m pip install -r requirements/dev.txt
ruff check .
ruff format --check tests ml
python -m pytest -q
(cd apps/web && npm test)
```

Le contrôle de formatage cible les tests et le paquet ML pour éviter de reformater les scripts historiques.
Les diagnostics manuels de scripts/diagnostics restent exclus de Pytest.
Les tests web utilisent Node 22.18 ou supérieur, sans serveur Next.js.

Le fichier requirements.txt installe les applications et les pipelines.
Pour un environnement ciblé, installer uniquement le fichier correspondant dans requirements/
(ingestion, streaming, api, dashboard, ml, notebooks, export ou dev).
Le backend Docker conserve son propre manifeste autonome.
Les anciennes expérimentations Spark et dbt demandent une installation séparée.

## Applications et prédictions

- Les cinq onglets Dash se trouvent dans `apps/dashboard/pages/`. Le badge indique **Gold** si la table fournit les colonnes de retard et **Démo** si les cibles sont simulées dans Dash. Gold indique la provenance, sans garantie de retards observés. La version historique du pipeline peut elle-même produire des estimations.
- Le backend sépare l’authentification JWT et les routes vols, prédictions et météo. Les commandes Uvicorn et les chemins HTTP restent identiques.
- Dash et le service de prédiction utilisent `ml/v1/inference.py` et les mêmes calculs cycliques que l’entraînement. Publier ensemble le classifieur et ses métadonnées. Des colonnes incompatibles désactivent le modèle. Sans métadonnées, le service conserve la prise en charge de l'ancien format Kafka et Dash utilise son estimation de secours.
- La carte Next.js conserve ses 18 vols simulés. Les contrôles de recherche, filtres, préférences et simulation sont séparés dans `apps/web/components/`. Les hooks gèrent le temps et le rendu de la carte.
- GitHub Actions vérifie aussi le typage et la compilation Next.js après `npm ci`.
