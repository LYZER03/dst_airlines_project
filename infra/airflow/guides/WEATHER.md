# Météo CDG sous Airflow

Le DAG `dst_weather_cdg` est indépendant des DAG AF-KLM. Premier créneau prévu
le 28 décembre 2026 à 04 h UTC. Il est créé en pause, sans rattrapage Airflow,
avec une seule exécution active et aucune nouvelle tentative automatique.
Le cron AWS reste en place. Ce patch ne réalise aucune bascule.

## Simulation

Par défaut, `DST_WEATHER_MODE=simulate`. La tâche journalise la commande prévue.
Elle ne lance aucun processus et ne calcule pas les journées manquantes.
Le texte `--execute` dans le journal désigne la commande future uniquement.
Les cinq tests de `tests/airflow/test_airflow_weather.py` simulent le sous-processus.

## Fonctionnement prévu après autorisation

Le worker utilise `DST_PROJECT_ROOT` et le même dépôt Linux que cron.
Le lanceur `scripts/automation/daily_weather.sh` délègue à `run.sh`.
Ce dernier conserve les contrôles de volume et le verrou commun AF-KLM.
Le mode réel exige `DST_WEATHER_MODE=execute`, `DST_ENV=production`,
`DST_PRODUCTION_ENABLED=1` et un contrôle seul désactivé.

Le script métier examine les journées CDG présentes dans les horaires AF-KLM
au moment de l’exécution. Il cible jusqu’à 12 journées en attente, les plus
anciennes en premier. Les succès cohérents sont ignorés. Une relance recalcule
les besoins actuels, même si la date logique Airflow est ancienne.
L’heure de passage ne garantit pas la fin des traitements AF-KLM.

## Bascule et retour

Attendre la validation P0 et une autorisation distincte. Suivre la procédure
du README pour le seul calendrier météo. Ne jamais activer simultanément les
deux planificateurs pour ce traitement. Contrôler le volume réel, le chemin du
verrou et les traitements en cours avant la bascule. Un code 75 signale un
verrou indisponible. Consulter les journaux avant toute relance.

Vérifier après exécution les dates sélectionnées, les statuts SUCCESS et les
24 heures UTC par journée. En cas de retour à cron, mettre le DAG en pause,
attendre la fin des traitements et remettre le worker en simulation avant
de restaurer la ligne météo autorisée.
