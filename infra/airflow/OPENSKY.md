# Contrôle OpenSky LFPG

Proposition de passage à 10 h UTC après la tâche Windows de 05 h UTC et
ses deux reprises éventuelles. Ce décalage ne garantit pas la fin du transfert.
DAG créé en pause, sans rattrapage ni nouvelle tentative automatique.

Le mode par défaut `simulate` journalise la borne UTC sans démarrer le contrôle.
Le mode `audit` de `DST_OPENSKY_AUDIT_MODE` est réservé à une activation autorisée.
Il nécessite le worker Linux local avec le même HOME que le collecteur,
DST_PROJECT_ROOT absolu et le venv métier Python 3.11 ou supérieur avec PyMongo.
Ce mode lit la base locale dst_airlines sur le port 27017 et les archives
du compte courant. Ne pas l'utiliser comme test isolé.

La tâche prend le verrou partagé en lecture sans attendre. Si le verrou est
occupé en écriture, elle échoue. Elle vérifie les arrivées et les départs de
chaque date AF-KLM antérieure au jour UTC de fin d’intervalle. Elle compare
le journal SUCCESS, le manifeste unique, les identités Bronze, les empreintes
et le fichier processed. Un fichier pending du même couple est une anomalie.
Le contrôle relit l’ensemble des archives concernées à chaque passage.
Mesurer le coût et la durée du verrou avant une éventuelle activation.

Aucun OAuth2, appel fournisseur, import, déplacement de fichier ou correction.
Un échec appelle une inspection des journaux, sans rejeu automatique.

Un succès indique une cohérence des preuves présentes au moment du contrôle.
Il ne démontre ni l’arrivée de nouvelles dates ni le déclenchement automatique
sous Windows. P0 reste ouvert tant que le journal Windows, les fins de cron,
les nouvelles dates par rapport aux 39 journées et les 24 heures météo
par date n’ont pas été recoupés avec les imports.
