# Rejeu historique Kafka V2

Le flux V2 rejoue des mouvements historiques de CDG 2026 à partir de Gold.
Il utilise le topic `dst.cdg.prediction.requests.v2`, indépendant de
`live_flights_topic`. La V1 reste inchangée. Les deux commandes V2 démarrent
en simulation hors ligne par défaut.

## Parcours d’un événement

| Étape | Module | Contrôle |
| --- | --- | --- |
| Lecture Gold | extract | Copie locale, journée AF-KLM, ordre de décision UTC |
| Sérialisation | contracts | Version stricte, horizon, clé déterministe, absence de cible |
| Publication | producer | Lot validé, partition 0, confirmation individuelle |
| Lecture Kafka | consumer | Un événement à la fois, groupe propre à l’archive |
| Inférence | prediction_client | JWT en mémoire et métadonnées du modèle |
| Persistance | storage | Transaction et unicité événement-archive |
| Confirmation | consumer | Offset suivant après insertion ou doublon identique |

Le schéma de test est défini dans `schema.sql`. Les programmes ne lancent ni
Docker ni Kafka et n’installent pas le schéma. Ils n’appellent pas les fournisseurs.
La simulation ne vérifie ni la connectivité ni la disponibilité des données.

## Vérifications prévues avant activation

Depuis la racine du dépôt, avec les dépendances de développement installées,
les commandes suivantes sont réservées à la phase de tests. La date et
l’horizon servent uniquement d’exemple hors ligne.

```powershell
python -m pytest -q tests -k streaming_v2
python -m pipelines.streaming.v2.producer --start-date 2026-07-14 --end-date 2026-07-14 --horizon-minutes 60
python -m pipelines.streaming.v2.consumer
```

Pour un essai d’intégration autorisé après validation des couches amont,
utiliser un environnement isolé. Vérifier la copie Gold figée, l’archive P3
servie, les API locales et les droits SQL. Préparer séparément la table et
un topic V2 de test vide à une partition. Ne pas purger un topic existant.

1. Valider un petit lot sans publication et relever le nombre N de mouvements.
2. Publier ce lot seul et vérifier les N confirmations du producteur.
3. Consommer avec la même archive et une limite adaptée. Comparer les clés
   attendues avec les lignes persistées, puis vérifier l’offset du groupe.
4. Si un essai de doublons est autorisé, republier exactement le même lot.
   Vérifier N doublons et aucune ligne supplémentaire pour cette archive.

Un code de sortie nul sur lecture vide ne prouve pas la complétude du rejeu.
Les limites par défaut diffèrent entre production et consommation.

## Message JSON UTF-8

| Champ | Origine ou règle |
| --- | --- |
| schema_version | Chaîne fixe `2.0` |
| event_type | `cdg.historical.prediction` |
| movement_id | Identifiant Gold positif, hors entrée ML |
| target_date | Journée AF-KLM 2026 issue de gold_movements, distincte du jour UTC |
| feature_version | Version Gold stricte, horizon entier et historique glissant ou coupure avec fuseau |
| payload | Huit champs du contrat PredictionInput, issus de gold_ml_features_v2 |

Projeter explicitement les colonnes utiles. Exclure les cibles, horaires réels,
mesures météo observées, données OpenSky et secrets. Le client vérifie
le modèle actif avant de transmettre uniquement le résultat de prediction_body
à POST /v2/predict. Le JWT appartient à la requête HTTP du consommateur.

La clé ASCII est le SHA-256 du JSON normalisé par encode. Un rejeu identique
sur la même copie Gold conserve sa clé. Modifier les caractéristiques produit
une nouvelle clé. La clé ne déduplique pas les messages dans Kafka. Le stockage
devra gérer les doublons et identifier la version du modèle séparément.

decode refuse les champs supplémentaires, les clés JSON répétées, les messages
de plus de 16 Kio et les clés Kafka divergentes. Ne pas journaliser le message
brut. Les tests de contrat utilisent des données fictives.

## Extraction Gold

La fonction extract_events du module extract reçoit deux dates AF-KLM incluses
de 2026 et l’horizon explicite en minutes. Elle lit uniquement dst_gold_test
sur 127.0.0.1, avec DST_GOLD_TEST_PORT obligatoire et authentification libpq.
Elle requiert une copie Gold validée et figée. Aucun accès à l’import du module.

Le lot est ordonné par heure de décision UTC puis identifiant de mouvement.
La date UTC peut différer de la journée AF-KLM. Chaque mouvement éligible doit
avoir des variables alignées. Une erreur invalide le lot entier. Une période
sans mouvement éligible renvoie une liste vide.

La limite par défaut est de 5 000 événements, réglable jusqu’à 50 000. Une
ligne supplémentaire détecte le dépassement sans tronquer le lot. La connexion
est fermée avant la remise des événements au producteur. Aucun envoi Kafka.

## Producteur V2

Le module pipelines.streaming.v2.producer traite un lot puis se termine.
Il exige --start-date, --end-date et --horizon-minutes. Le paramètre --limit
reprend les bornes de l’extraction. Par défaut, seul le plan est affiché.

| Option | Accès |
| --- | --- |
| Aucune option de mode | Simulation locale sans lecture Gold ni connexion Kafka |
| --validate-test | Extraction et sérialisation complètes, sans Kafka |
| --publish-test | Validation puis publication vers un broker de test |

Les deux modes de test exigent DST_ENV=test et DST_PRODUCTION_ENABLED absent
ou à zéro. La publication exige en plus DST_KAFKA_PUBLISH_ENABLED=1 et
DST_KAFKA_TEST_PORT explicite. Utiliser uniquement un broker local isolé,
avec des adresses annoncées locales et le topic V2 déjà provisionné.
Le producteur vérifie son existence avant de commencer. Aucun changement de
Docker, de topic ou de configuration du broker n’est prévu par ce module.

La partition 0 conserve l’ordre du lot pour un seul producteur. Chaque envoi
attend sa confirmation avant le suivant. L’ordre ne couvre pas plusieurs lots
concurrents. Un lot vide ne contacte pas Kafka. Les confirmations portent sur
Kafka uniquement, sans preuve de traitement par le consommateur.

La publication du lot n’est pas atomique. Un délai dépassé peut laisser un
envoi livré sans confirmation. Contrôler les clés déjà traitées avant toute
reprise. Le stockage déduplique les événements pour chaque archive.

## Client de prédiction local

Utiliser une instance de PredictionClient par consommateur synchrone, dans
un bloc with. Sa création ne déclenche aucun appel HTTP. DST_ENV doit valoir
test et DST_PRODUCTION_ENABLED doit être absent ou à zéro.

Les ports DST_BACKEND_TEST_PORT et DST_PREDICTION_TEST_PORT sont obligatoires.
Les deux services de test doivent écouter sur 127.0.0.1 et partager leur
configuration JWT. Injecter DST_STREAMING_TEST_EMAIL et DST_STREAMING_TEST_PASSWORD
dans le processus consommateur uniquement. Ne pas les inscrire dans Git, dans
les arguments, dans Kafka ou dans les journaux. Le client ne reçoit pas la
clé de signature du serveur.

La première prédiction demande un jeton au backend puis les métadonnées du
modèle au service de prédiction. Le jeton reste en mémoire. Un HTTP 401 sur
une route protégée autorise une seule reconnexion et un nouvel essai. Les
autres erreurs et délais dépassés sont remontés au consommateur sans renvoi
automatique. Les redirections et les proxys d’environnement sont désactivés.

Seul le corps PredictionInput est transmis. Chaque réponse doit correspondre
aux métadonnées initiales. L’API actuelle ne fournit pas d’identifiant unique
d’archive. Deux entraînements avec les mêmes métadonnées restent indiscernables.
Conserver la même archive pendant le rejeu.

## Stockage PostgreSQL de test

Le script schema.sql est destiné à une installation séparée et autorisée
dans dst_gold_test. Il crée dst_streaming.predictions_v2 sans modifier les
tables Gold ou live_predictions. La création conditionnelle ne migre pas
une table préexistante. Le rôle du consommateur a besoin de USAGE sur le
schéma et de SELECT et INSERT sur cette table.

Utiliser open_store dans un bloc with. La connexion locale exige DST_ENV=test,
DST_PRODUCTION_ENABLED absent ou à zéro, DST_STREAMING_WRITE_ENABLED=1 et
DST_GOLD_TEST_PORT explicite. Utiliser les paramètres d’authentification libpq.

DST_STREAMING_ARCHIVE_ID correspond au nom du répertoire d’archive généré
par P3, sans son chemin parent. Vérifier sa correspondance avec le modèle
effectivement servi avant chaque rejeu. Cette association est déclarative
tant que l’API ne renvoie pas l’identifiant d’archive.

La clé primaire associe la clé de l’événement à l’archive. Chaque appel à
save revalide le contrat et ouvre une transaction. Il renvoie True après
insertion et False pour un doublon identique. Un résultat divergent provoque
une erreur sans écrasement. Une autre archive conserve sa propre prédiction.

Le consommateur confirme l’offset Kafka uniquement après le retour
normal de save, y compris pour un doublon. Une erreur de validation, d’écriture
ou de commit doit interrompre le traitement sans confirmer cet offset.
La déduplication porte sur le stockage et ne supprime pas les appels HTTP répétés.

## Consommateur V2

Le module pipelines.streaming.v2.consumer affiche son plan hors ligne par défaut.
Le mode --consume-test exige les paramètres de test des sections précédentes,
DST_KAFKA_CONSUME_ENABLED=1 et DST_STREAMING_WRITE_ENABLED=1. Le topic V2
doit déjà exister. Utiliser uniquement le broker isolé, sans redirection
vers un cluster externe. La partition 0 est réservée au rejeu P7.5.

Le groupe est propre à DST_STREAMING_ARCHIVE_ID. Sans offset valide, il lit
depuis le premier message encore conservé. Changer d’archive peut donc
relire tous les lots disponibles. Vérifier la compatibilité des lots et
l’archive servie avant chaque démarrage.

Le consommateur lit un message à la fois, vérifie la clé et le contrat,
demande la prédiction, puis attend la validation PostgreSQL. Il confirme
explicitement l’offset suivant pour la partition traitée. Un doublon
identique est considéré comme traité. La confirmation automatique est désactivée.

La limite par défaut est de 100 messages. Une lecture vide après 15 secondes
arrête le processus. Ces paramètres sont réglables par --limit et --idle-seconds.
Une lecture vide ne démontre pas à elle seule que tout le lot a été traité.

En cas d’erreur, le consommateur s’arrête sans passer au message suivant.
Si le commit Kafka échoue après validation SQL, vérifier l’offset du groupe
avant reprise. Le message peut être livré de nouveau et l’API appelée à nouveau.
Un message invalide reste bloquant. Aucun saut automatique ni suppression.

## Reprise après incident

Les deux systèmes valident indépendamment leurs opérations. Un arrêt après
l’écriture SQL peut entraîner une nouvelle prédiction pour le même message.
Les erreurs de traitement indiquent l’étape, la partition et l’offset sans
afficher le contenu du message.

| Étape en échec | Contrôle avant reprise |
| --- | --- |
| Décodage | Vérifier le contrat et la clé. Ne pas avancer manuellement l’offset. |
| Prédiction | Vérifier le compte, l’horizon, le modèle et la disponibilité des API. |
| Stockage | Contrôler le schéma, la transaction et les éventuelles divergences. |
| Confirmation Kafka | Vérifier l’offset du groupe et la ligne SQL déjà validée. |

Reprendre avec le même groupe et la même archive après correction. Changer
l’identifiant d’archive modifie aussi le groupe et le périmètre de déduplication.
Les métadonnées du modèle ne suffisent pas à certifier l’identité de l’archive.


## Rejeu expérimental isolé (P7.9)

Seule la version Gold 2026.1-h60-rolling-simlag60 est admise en mode
simulated, avec horizon et latence de 60 minutes. Ce rejeu rétrospectif
ne mesure pas les performances en temps réel. Aucun changement de version
Gold, de clé Kafka ou de schéma SQL.

Pour cet essai uniquement, définir simultanément DST_ENV=test,
DST_PRODUCTION_ENABLED=0 et DST_STREAMING_ALLOW_SIMULATED=1 dans chaque
processus concerné (producteur, consommateur et API de prédiction de test).
Conserver les protections JWT, publication, consommation et écriture.
Utiliser une instance locale distincte de l'API avec l'archive P3 vérifiée.
Une requête HTTP ou un message Kafka ne peut pas activer ce mode.

Commencer par --validate-test sans publication. Vérifier la concordance
de la version, du mode, de l'horizon et de l'identifiant d'archive avant
le rejeu. Arrêter les processus de test et retirer l'option après l'essai.
Ne pas définir cette option dans les services permanents ou dans Airflow.
