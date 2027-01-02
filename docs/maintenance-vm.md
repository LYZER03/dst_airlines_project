# Vérifier DST Airlines sur la VM Ubuntu

Ce guide concerne la VM de test déjà configurée. Pour découvrir le projet sans
accès au serveur, suivre la [prise en main](prise-en-main.md).

## Premier contrôle en deux minutes

Depuis PowerShell, utiliser `ssh dst-airlines` si cet alias est configuré.
Dans le terminal Bash de la VM, charger les raccourcis à chaque connexion.

```bash
source "$HOME/dst_deploy/airlines.sh"
p8 ps
v3 ps
df -h /
```

`p8` regroupe le site, le backend qui lit les vols et le service de prédiction V2.
`v3` pilote séparément la prédiction rétrospective V3. Les quatre services doivent
afficher `healthy`. Si le fichier est absent, vérifier le compte et la VM avec
`whoami` et `hostname`. Les raccourcis et les secrets restent sur la VM.

Vérifier ensuite les chemins utilisés par le site et par la V3.

```bash
curl -sS -o /dev/null -w 'Site P8 %{http_code}\n' http://127.0.0.1:13000/
curl -sS -o /dev/null -w 'Vols %{http_code}\n' http://127.0.0.1:13000/api/backend/v2/flights
curl -sS -o /dev/null -w 'Modèle V2 %{http_code}\n' http://127.0.0.1:13000/api/prediction/v2/model/info
curl -sS -o /dev/null -w 'Santé V3 %{http_code}\n' http://127.0.0.1:18003/health
curl -sS -o /dev/null -w 'Modèle V3 %{http_code}\n' http://127.0.0.1:18003/v3/model/info
```

| Résultat | Interprétation et suite |
|---|---|
| Site P8 et santé V3 à 200 | Les deux points d’entrée répondent. Le port 3000 dessert un autre site sur cette VM. |
| Vols et modèles à 401 sans jeton | Les routes refusent l’accès anonyme comme prévu. Un 200 sur ces routes sans jeton mérite un signalement immédiat. |
| 401 avec connexion | Se reconnecter pour renouveler le jeton. Ne jamais le copier dans le canal d’équipe. |
| 422 sur une prédiction | Vérifier les champs et l’heure de décision. Pour un départ à 15 h UTC avec un horizon de 60 minutes, saisir 14 h UTC. |
| 502, 503, 504 ou absence de réponse | Relever la route, l’heure et le service concerné. Consulter les journaux ci-dessous. |

Un refus anonyme valide la protection de la route. Pour confirmer la lecture Gold,
se connecter au site P8 et consulter `/historique` sur une date chargée, par
exemple le 21 décembre 2026. Pour tester une inférence, suivre le
[guide des API du site](../apps/web/API.md) pour le routage V2.
La V3 se consulte directement sur le port 18003. Ses routes sont
`GET /v3/model/info` et `POST /v3/predict`.

## Localiser une panne

| Symptôme | Commande à lancer dans Bash |
|---|---|
| Site inaccessible | `p8 logs --tail 50 web` |
| Connexion, vols, statistiques ou météo indisponibles | `p8 logs --tail 50 backend` |
| Échec de prédiction V2 | `p8 logs --tail 50 prediction` |
| Échec de prédiction V3 | `v3 logs --tail 50 prediction-v3` |
| Disque qui se remplit | `docker system df` puis `du -h --max-depth=1 "$HOME" | sort -hr | head` |

Le backend lit quatre tables de `dst_gold_test` avec le compte `dst_api_reader`.
Il consulte
`gold_movements`, `gold_daily_kpis`, `gold_route_stats` et `gold_hourly_traffic`.
Un refus sur `gold_ml_features_v2` est attendu pour ce compte. Ne pas élargir
ses droits pour exécuter un diagnostic ML.

Si les vols sont anciens, distinguer la date du lot Gold de l’état de la collecte.
Consulter le [guide des scripts](../scripts/README.md) et le
[suivi OpenSky sous Windows](opensky-automation.md). Une relance de collecte
consomme du quota. Vérifier les tâches Cron existantes avant toute relance.

## Retrouver la version et préparer un retour arrière

Les commandes suivantes ne remplacent aucun conteneur.

```bash
git -C "$HOME/dst_airlines_project" log -1 --oneline
p8 config --images
v3 config --images
docker image ls --filter 'reference=*:rollback-*'
```

Comparer la colonne `IMAGE` de `p8 ps` et `v3 ps` aux images demandées par
`config --images`. Mettre Git à jour ne remplace pas les conteneurs en cours.

Repères du 2 janvier 2027, à revérifier avant chaque intervention.

| Service | Image observée | Image précédente conservée |
|---|---|---|
| Backend | `dst_p8-backend:d4ab31b` | `dst_p8-backend:rollback-20270102-114320` |
| Prédiction V2 | `dst-prediction:d4ab31b` | `dst_p8-prediction:rollback-20270102-114320` |
| Prédiction V3 | `dst-prediction:d4ab31b` | `dst_v3_demo-prediction-v3:rollback-20270102-114320` |
| Web | `dst_p8-web:fix-simulated-v1` | Site conservé lors de cette mise à jour |

Les deux prédictions partagent une image. La V2 lit ses modèles dans `/models`
et la V3 dans `/archive`. Les chemins sources sont définis dans
`~/dst_deploy/p8/.env`. Conserver ce fichier hors de Git.

En cas de régression confirmée, la personne chargée du déploiement vérifie la
présence de l’ancienne image et sauvegarde le fichier concerné dans
`~/dst_deploy/p8/`. Pour P8, `compose.backend-d4ab31b.yml` contient **les deux**
services backend et prédiction. Pour V3, utiliser `compose.v3-d4ab31b.yml`.
Changer uniquement l’image du service concerné, vérifier `config --images`,
puis recréer ce seul service pendant une fenêtre d’intervention. Exemple pour
le backend uniquement, avec une courte interruption possible.

```bash
p8 up -d --no-deps --no-build --wait --wait-timeout 120 backend
```

Refaire les contrôles HTTP et la lecture authentifiée. Si la panne persiste,
conserver les journaux et signaler l’incident. Les étiquettes de retour arrière
ne sauvegardent ni les données ni les modèles. Éviter les suppressions globales
Docker, y compris les volumes détachés de récupération et de test.

**À transmettre à l’équipe** — heure UTC, service, version, route, code HTTP,
dernier contrôle réussi et extrait de journal expurgé. Garder les mots de passe,
jetons, fichiers de secrets et sorties complètes de `config` hors des messages.
