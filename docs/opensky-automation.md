# OpenSky LFPG — collecte quotidienne et rattrapage

Le PC Windows conserve le client OAuth2 dans `~/.opensky/credentials.json`.
Il demande le plan par SSH, récupère les vols LFPG et transmet chaque JSON par SCP.
La VM vérifie le SHA256, importe avec le chargeur Bronze existant et confirme l'archivage.
Aucun identifiant OpenSky ne transite vers AWS. Le cron AF-KLM et météo reste inchangé.

## Fonctionnement

- AWS sélectionne les dates UTC passées de bronze_schedules pour AF-KLM à CDG.
  J-1 passe en premier, puis les jours antérieurs du plus ancien au plus récent.
  Arrivées et départs sont contrôlés séparément. Un jour sans document AF-KLM reste hors périmètre.
- Une direction est complète si un seul manifeste recense les mêmes identités que Bronze
  et si le journal SUCCESS confirme le même volume. Les incohérences déclenchent une
  reprise avec le fichier original ou une intervention en cas de conflit.
- Le PC réutilise un export local unique. En présence de plusieurs versions, vérifier
  manuellement les empreintes. Ne pas supprimer les originaux.
- La tâche réserve jusqu'à 24 appels de vols sur 24 h glissantes avec 3 secondes entre
  réservations, et au plus une tentative par couple et par heure. Les transferts de
  fichiers existants ne consomment aucun crédit. Les appels manuels et les autres
  clients du compte sont hors de ce compteur local.
- HTTP 404 laisse la direction en attente et permet la suite. 401, 403, 429 ou une
  erreur réseau interrompent le passage. Pour 429, le client enregistre le délai fourni
  par OpenSky, sinon 24 heures. Voir la [documentation OpenSky](https://openskynetwork.github.io/opensky-api/rest.html).
- La VM prend le verrou partagé logs/afklm.lock par opération. Un import RUNNING
  récent reste réservé pendant 30 minutes. Le verrou est libéré pendant les appels API.
- Les fichiers transitent dans ~/dst_data/opensky sous un nom caché finissant par .part,
  puis dans pending après contrôle SHA256. Un import confirmé passe dans processed.
  Une interruption peut laisser une écriture partielle. Les reprises vérifient les identités
  et le manifeste avant de compléter les observations. Un conflit nécessite une revue.
  Un candidat unique de rapprochement ne prouve pas l'identité d'un vol.

## Lire le bilan Windows

- **Confirmés** regroupe les imports complets.
- **Partiels** indique que certaines observations ont été mises en quarantaine.
  Le journal MongoDB indique `PARTIAL`. L’audit Airflow signale `import_partiel`
  et Silver exclut cette direction. Un lot partiel cohérent et archivé ne sera
  pas demandé à nouveau. Si des observations manquent, la reprise reste possible.
- **Différés** compte les reports liés au budget local, au délai entre tentatives
  ou à la limite du passage. Attendre la prochaine exécution.
- **Erreurs** compte les échecs à examiner. Un report local ou un import partiel
  seul ne provoque plus de code 1. Les erreurs fournisseur restent signalées.

Voir le [guide d’import](opensky-import.md) pour retrouver une ligne en quarantaine.

## Mise en service après validation

Prévoir un accord distinct pour la fusion, le déploiement et l'activation.
Les deux dépôts doivent être sur main, à une version incluant ces modules.
Le compte Windows doit pouvoir joindre dst-airlines en SSH sans interaction, clé
d'hôte déjà vérifiée. Le dossier AWS ~/dst_data/opensky doit être privé et accessible
à ubuntu. Le lanceur contrôle le volume dst_mongodb_data et le port local 27017.

Depuis la racine Windows, simulation du plan sans appel fournisseur ni écriture MongoDB :

```powershell
.\.venv\Scripts\python.exe -B -m scripts.automation.opensky_windows
```

Le script `scripts/automation/register_opensky.ps1` sans paramètre retourne le XML
sans enregistrer la tâche. Après accord, le paramètre `-Install` crée la tâche
« DST Airlines - OpenSky LFPG » pour le compte courant. Aucun mot de passe stocké.
La tâche quotidienne de 05 h UTC exige une session Windows ouverte et le réseau.
Le déclencheur de connexion attend une minute. Deux reprises espacées d'une heure
sont prévues en cas d'échec. Pas d'exécution simultanée. Une machine éteinte ou
déconnectée attend la prochaine session. Utiliser un dépôt Windows stable sur main.

Le mode manuel d'écriture exige --execute et DST_PRODUCTION_ENABLED=1.
Le mode --scheduled de la tâche avec --execute vérifie la branche main.
Le paramètre --limit 1 permet un premier essai contrôlé après autorisation.
Le journal local est ~/DST_Airlines_exports/opensky/sync.log. Code 0 si le passage
se termine sans erreur, 1 pour un élément différé ou à vérifier, 2 pour une interruption
du client. Le plan suivant permet de vérifier ce qui reste après un passage limité.
Pour suspendre les nouveaux lancements, désactiver la tâche dans le Planificateur Windows.

## Validation

Tests hors ligne avec le Python du projet et pytest :

```bash
python -m pytest -q tests/bronze/test_opensky_sync.py tests/bronze/test_opensky_auth.py tests/bronze/test_opensky_flights.py
```

Avant activation, contrôler la simulation, les permissions SSH/SCP, la sauvegarde,
puis une direction manquante. Vérifier le manifeste, le journal, les observations,
l'archive et l'absence de nouvelle collecte au passage suivant. Si le plan est vide,
attendre une nouvelle date AF-KLM sans rejouer les exports déjà importés.
