# Infrastructure DST Airlines

Compose v2 avec prise en charge de `--wait`. Toutes les commandes partent de la racine du dépôt.
Le profil streaming ajoute un broker KRaft. Les clients Python restent sur l’hôte.

## Sur la VM existante, vérifier avant de démarrer

Ces commandes lisent les montages actuels sans modifier de volume ni afficher les mots de passe.

```bash
docker compose version
docker compose --profile '*' ps -a
docker inspect dst_mongodb dst_postgres --format '{{.Name}} {{range .Mounts}}{{.Name}} {{.Destination}} {{end}}'
docker volume inspect dst_mongodb_data dst_postgres_data --format '{{.Name}}'
docker compose --profile '*' config --volumes
docker compose --profile streaming config --format json | python3 -c 'import json,sys; print({k:v["name"] for k,v in json.load(sys.stdin)["volumes"].items()})'
```

Comparer le dernier résultat aux noms relevés par `docker inspect`. Les valeurs par défaut sont
`dst_mongodb_data` pour `/data/db` et `dst_postgres_data` pour `/var/lib/postgresql/data`.
Si MongoDB utilise un autre volume, remplacer son nom dans la commande d’inspection et conserver
sa valeur exacte dans `MONGO_VOLUME_NAME`. L’ancien exemple indiquait `dst_mongodb_recovery`.
Ne pas écraser le fichier .env existant. En cas d’écart, suspendre le démarrage et identifier
le bon volume. Un nom inconnu peut créer une base vide. Vérifier la sauvegarde existante.
Ne jamais lancer `docker compose down -v` sur cette VM.

Les noms de conteneurs et les versions des deux bases sont conservés. Une prochaine commande
`up` peut recréer les conteneurs pour appliquer les nouvelles sondes ou les ports. Prévoir une
fenêtre hors ingestion. Les profils ne désactivent pas les conteneurs déjà actifs.
Les anciens conteneurs Mongo Express et Jupyter restent sur la VM tant qu’on ne les arrête pas.
Enregistrer les notebooks, sauvegarder les fichiers locaux et arrêter seulement les services
identifiés dans leur projet Compose d’origine. Conserver les volumes.

## Transition depuis ZooKeeper

KRaft démarre un **nouveau cluster vide**. Aucun transfert des topics, messages, droits ou
positions des consommateurs. Ne jamais monter les anciens volumes dans KRaft. Ne pas lancer
`up` avec le profil streaming dans le projet existant, car Compose pourrait remplacer le service kafka.
Ne pas utiliser `--remove-orphans`.

1. Conserver la révision, le projet Compose et la configuration en service. Relever les montages et les configurations des topics. Adapter les noms aux conteneurs constatés.

   ```bash
   docker inspect dst_kafka dst_zookeeper --format '{{.Name}} {{json .Mounts}}'
   docker exec dst_kafka kafka-topics --bootstrap-server localhost:9092 --describe
   docker exec dst_kafka kafka-consumer-groups --bootstrap-server localhost:9092 --all-groups --describe
   docker volume ls --format '{{.Name}}'
   ```

2. Suspendre les producteurs, laisser les consommateurs finir et vérifier le retard de chaque groupe. Le consommateur du dépôt utilise `auto_offset_reset="latest"` sans `group_id` explicite. Une liste de groupes vide ne prouve donc pas que tous les vols ont été traités. Rapprocher les derniers envois des journaux du consommateur et de la table `live_predictions` avant son arrêt. Sauvegarder Kafka et ZooKeeper et vérifier la restauration. Si des messages, configurations ou offsets doivent être transférés, suspendre la bascule et préparer leur migration.
3. Seulement si un cluster neuf convient, confirmer que le nom de volume KRaft est libre et distinct de tous les anciens volumes. Arrêter le broker puis ZooKeeper dans l’ancien projet sans les supprimer. Depuis la nouvelle révision, lancer uniquement Kafka dans un projet séparé.

   ```bash
   docker compose -p dst-kraft --profile streaming up -d --wait kafka
   docker compose -p dst-kraft exec -T kafka kafka-metadata-quorum --bootstrap-server kafka:29092 describe --status
   ```

4. Vérifier les topics et recréer la configuration attendue de `live_flights_topic`. Tester sur un topic temporaire, puis démarrer le consommateur et attendre son abonnement avant de relancer le producteur. Les clients sur la VM utilisent localhost:9092. Le nom kafka:29092 reste interne au réseau du nouveau projet. Garder le même projet, volume et identifiant aux redémarrages.
5. Pour revenir en arrière, suspendre les clients et préserver les nouveaux messages éventuels. Arrêter KRaft avec `docker compose -p dst-kraft --profile streaming stop kafka`. Relancer avec la configuration d’origine ZooKeeper puis Kafka, contrôler les topics et offsets avant de rouvrir les flux. Les nouvelles écritures ne se répliquent pas vers l’ancien cluster.

## Installation neuve

Copier .env.example vers .env et renseigner PG_PASSWORD. Choisir une seule commande.
Pour un cluster indépendant, générer un KAFKA_CLUSTER_ID unique avant le premier démarrage
avec `docker run --rm confluentinc/cp-kafka:7.9.11 kafka-storage random-uuid`.

| Commande | Services |
|---|---|
| `docker compose up -d --wait` | MongoDB et PostgreSQL |
| `docker compose --profile streaming up -d --wait` | Les deux bases et Kafka |

Le mode combiné broker et contrôleur convient à la démonstration sur une VM, sans haute disponibilité.
Voir la [configuration Confluent](https://docs.confluent.io/platform/7.9/installation/docker/config-reference.html).
Pour arrêter uniquement Kafka après les clients, utiliser `docker compose --profile streaming stop kafka`.

## Poste Windows et accès par SSH

Depuis PowerShell, garder ce tunnel ouvert pendant les accès aux bases. Remplacer HOTE_EC2
par le nom de la VM et ajouter l’option SSH -i si nécessaire. Laisser les ports des bases fermés sur Internet.

```powershell
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:27018:127.0.0.1:27017 -L 127.0.0.1:5433:127.0.0.1:5432 ubuntu@HOTE_EC2
```

- MongoDB Compass utilise `mongodb://127.0.0.1:27018/dst_airlines` avec les identifiants requis par la VM.
- DBeaver utilise PostgreSQL sur 127.0.0.1, port 5433, base dst_db. Privilégier un compte de lecture seule.
- Dans le .env **du PC**, définir PG_HOST=127.0.0.1, PG_PORT=5433, PG_DB=dst_db, PG_USER et PG_PASSWORD avec ce compte. Retirer toute surcharge POSTGRES_URI de la session et du .env local. Pour Python et MongoDB, utiliser MONGO_URI=mongodb://127.0.0.1:27018.

Depuis un second terminal à la racine du dépôt, créer l’environnement une fois.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements/notebooks.txt
.\.venv\Scripts\python.exe -m jupyterlab
```

Ouvrir `notebooks/L5_ML.ipynb` pour la simulation sans connexion. Pour travailler hors ligne
sur Gold, une fois la table construite, lancer dans un autre terminal pendant le tunnel SSH

```powershell
.\.venv\Scripts\python.exe -m ml.export_gold
```

L’export lit toute la table en mémoire dans une transaction en lecture seule. Il refuse une
table vide et un deuxième export du même jour UTC. Utiliser un disque local NTFS prenant en
charge les liens physiques. Fermer le tunnel après l’export. Dans un notebook local du dossier
notebooks, remplacer la date par celle du fichier affiché.

```python
import pandas as pd
gold = pd.read_parquet("../data/exports/gold_ml_features_YYYY-MM-DD.parquet")
gold.shape
```

Les exports sont ignorés par Git. Effacer les sorties contenant des données réelles avant de
partager un notebook. Le script d’entraînement existant continue de lire PostgreSQL.

## Contrôles

`python3 infra/ci/compose_check.py` valide les profils sans démarrer de service sous Linux avec Compose.
GitHub Actions teste les bases temporaires, l’export, Kafka après recréation, l’image backend
et les imports du notebook sur Windows.
