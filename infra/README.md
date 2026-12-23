# Infrastructure DST Airlines

Compose v2 avec prise en charge de `--wait`. Toutes les commandes partent de la racine du dépôt.
Les services Python et Next.js continuent de tourner sur l’hôte. Le profil streaming lance le broker
et ZooKeeper. Le producteur et le consommateur restent des processus Python distincts.

## Sur la VM existante, vérifier avant de démarrer

Ces commandes lisent les montages actuels sans modifier de volume ni afficher les mots de passe.

```bash
docker compose version
docker compose --profile '*' ps -a
docker inspect dst_mongodb dst_postgres --format '{{.Name}} {{range .Mounts}}{{.Name}} {{.Destination}} {{end}}'
docker volume inspect dst_mongodb_data dst_postgres_data --format '{{.Name}}'
docker compose --profile '*' config --volumes
docker compose config --format json | python3 -c 'import json,sys; print({k:v["name"] for k,v in json.load(sys.stdin)["volumes"].items()})'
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
Les données Kafka et ZooKeeper ne bénéficient d’aucune nouvelle garantie de persistance.
Avant de recréer le broker, vérifier les messages en attente et les montages de ces deux services.

## Nouvelle installation

Copier .env.example vers .env sans remplacer un fichier existant. Renseigner PG_PASSWORD.
PostgreSQL réutilise les identifiants du volume initialisé. Les deux autres secrets
sont vérifiés au démarrage des services concernés. Les placer dans .env avant d’activer le profil.

| Profil | Services supplémentaires | Accès depuis la machine Docker |
|---|---|---|
| Par défaut | MongoDB et PostgreSQL | 127.0.0.1 sur 27017 et 5432 |
| streaming | ZooKeeper et Kafka | localhost:9092, depuis Compose kafka:29092 |
| admin | Mongo Express | http://127.0.0.1:8081 avec dst_admin et MONGO_EXPRESS_PASSWORD |
| notebook | Jupyter | http://127.0.0.1:8888 avec JUPYTER_TOKEN |

```bash
docker compose up -d --wait
docker compose --profile streaming up -d --wait
docker compose --profile admin up -d --wait
docker compose --profile notebook up -d --build --wait
docker compose --profile '*' up -d --build --wait
docker compose --profile '*' ps
```

Choisir la commande du profil voulu. Pour désactiver uniquement les services facultatifs
après avoir arrêté les clients Kafka et sauvegardé les notebooks ouverts, utiliser
`docker compose --profile '*' stop mongo-express jupyter kafka zookeeper`.
Les services MongoDB et PostgreSQL restent actifs.

## Accès distant et Jupyter

Les ports sont publiés sur la boucle locale IPv4. Les accès directs à l’adresse publique
de la VM doivent passer par un tunnel. Exemple à lancer depuis le PC en remplaçant HOTE_EC2.

```bash
ssh -N -L 8081:127.0.0.1:8081 -L 8888:127.0.0.1:8888 ubuntu@HOTE_EC2
```

Dans Jupyter, ouvrir `work/L5_ML.ipynb`. Le montage `./notebooks:/home/jovyan/work` est conservé.
Les modules ml et shared sont copiés à la construction de l’image, sans les modèles ni le .env.
Relancer le profil notebook avec `--build` après modification de ces modules.
Le notebook utilise des données simulées par défaut. L’accès à PostgreSQL depuis le conteneur
utilise le nom postgres. Le compte jovyan doit pouvoir écrire dans le dossier notebooks.
Le suivi MLflow reste disponible dans l’environnement ML de l’hôte.

## Contrôle hors ligne

`python3 infra/ci/compose_check.py` vérifie les huit combinaisons par `docker compose config`
avec des valeurs factices, sans démarrer de service. Le workflow Docker teste aussi les images
et les services sur des runners GitHub temporaires distincts de la VM.
