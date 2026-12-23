# DST Airlines

Projet de certification Data Engineer pour l’analyse et la prédiction des retards de vols. La carte Next.js simule 18 vols européens. Le tableau de bord Dash explore les données historiques et les prédictions du pipeline. Les deux interfaces fonctionnent indépendamment.

## Lancer la carte

Avec Node.js 22.18 ou supérieur, depuis la racine du dépôt, ouvrir un terminal dédié.

```sh
cd apps/web
npm ci
npm run dev
```

Ouvrir [localhost:3000](http://localhost:3000). Aucune base ni clé API n’est nécessaire. Le [guide Next.js](apps/web/README.md) décrit les tests et l’export statique. La simulation reste locale au navigateur. Pour afficher les vols réels, il faudra fournir notamment des coordonnées, un cap et un horaire d’arrivée en plus des scores du backend.

## Retrouver les modules

| Ancien emplacement | Nouveau chemin | Rôle |
|---|---|---|
| frontend | [apps/web](apps/web) | Carte Next.js et TypeScript |
| src/dashboard | [apps/dashboard](apps/dashboard) | Analyse Dash, thème et mode démo |
| src/api/api.py | [services/prediction](services/prediction) | FastAPI de classification, port 8000 |
| src/api/backend.py | [services/backend](services/backend) | FastAPI avec JWT, port 8001 |
| src/ingestion/etl_batch | [pipelines/batch](pipelines/batch) | MongoDB Bronze et Silver, PostgreSQL Gold |
| src/ingestion/streaming_kafka | [pipelines/streaming](pipelines/streaming) | Production et consommation Kafka |
| src/ml_engine | [ml](ml) | Entraînement, métriques, modèles et MLflow |
| Dockerfile | [infra/jupyter](infra/jupyter) | Image des notebooks |
| tests_utils et scripts Kafka manuels | [scripts/diagnostics](scripts/diagnostics) | Contrôles manuels pouvant contacter des services externes |

Les chemins et connexions sont centralisés dans [shared/config.py](shared/config.py). Les tests automatiques sont dans [tests](tests) et [apps/web/tests](apps/web/tests).

## Préparer Python et les données

Depuis la racine, créer un environnement Python 3.11 ou 3.12. Sous Windows PowerShell, utiliser `.venv\Scripts\Activate.ps1` pour l’activer et `Copy-Item .env.example .env` pour créer la configuration si elle n’existe pas.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
```

- Pour Dash seul, lancer `python -m apps.dashboard.main` puis ouvrir [localhost:8050](http://localhost:8050). Sans données Gold accessibles, Dash génère des exemples. Sans classifieur, il utilise une heuristique.
- Pour Docker Compose, renseigner PG_PASSWORD, MONGO_EXPRESS_PASSWORD et JUPYTER_TOKEN dans .env puis exécuter `docker compose up -d`. Les six services sont MongoDB, Mongo Express, PostgreSQL, ZooKeeper, Kafka et Jupyter. Les ports publiés sont destinés à un environnement local isolé. Un volume PostgreSQL existant conserve ses identifiants jusqu’à leur modification en base.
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

## Alimenter le pipeline

Le pipeline Bronze AF-KLM alimente bronze_schedules. Les collections MongoDB bronze_weather et bronze_flights doivent déjà être alimentées. **Silver efface le contenu de silver_flights et Gold remplace la table gold_ml_features.** Tester sur une copie des données.

```sh
python -m pipelines.batch.transform_silver
python -m pipelines.batch.build_gold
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
(ingestion, streaming, api, dashboard, ml, notebooks ou dev).
Le backend Docker conserve son propre manifeste autonome.
Les anciennes expérimentations Spark et dbt demandent une installation séparée.

## Applications et prédictions

- Les cinq onglets Dash se trouvent dans `apps/dashboard/pages/`. Le badge indique **Gold** si la table fournit les colonnes de retard et **Démo** si les cibles sont simulées dans Dash. Gold indique la provenance, sans garantie de retards observés. La version historique du pipeline peut elle-même produire des estimations.
- Le backend sépare l’authentification JWT et les routes vols, prédictions et météo. Les commandes Uvicorn et les chemins HTTP restent identiques.
- Dash et le service de prédiction utilisent `ml/inference.py` et les mêmes calculs cycliques que l’entraînement. Publier ensemble le classifieur et ses métadonnées. Des colonnes incompatibles désactivent le modèle. Sans métadonnées, le service conserve la prise en charge de l'ancien format Kafka et Dash utilise son estimation de secours.
- La carte Next.js conserve ses 18 vols simulés. Les contrôles de recherche, filtres, préférences et simulation sont séparés dans `apps/web/components/`. Les hooks gèrent le temps et le rendu de la carte.
- GitHub Actions vérifie aussi le typage et la compilation Next.js après `npm ci`.
