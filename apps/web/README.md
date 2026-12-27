# DST Airlines • Frontend Next.js

Deux parcours partagent la même interface. La carte de démonstration fonctionne seule sur `/`. Le menu **Simulation → Accéder à l’historique CDG** ouvre `/historique`, qui nécessite les services FastAPI et un compte de test. Le dashboard Dash reste indépendant.

## Développement local

Utiliser Node.js 22.18 ou ultérieur et npm. Depuis la racine du dépôt, dans un environnement de développement dédié au frontend, les commandes prévues sont les suivantes.

```sh
cd apps/web
npm ci
npm run dev
```

Ouvrir http://localhost:3000 pour la démo. Pour tester la connexion, passer par le serveur HTTP qui relaie les routes décrites dans [API.md](API.md). Le serveur Next.js seul ne configure pas ce relais.

## Démonstration

Les 18 vols, leurs horaires, leurs trajectoires et leurs risques sont simulés. Le temps avance à 5× au démarrage. Régler la vitesse ou mettre la simulation en pause depuis le menu Simulation.

- Utiliser `/` pour rechercher, puis les flèches et Entrée pour sélectionner un vol.
- Zoomer avec la molette, le pincement ou les boutons. Déplacer la carte interrompt le suivi.
- Modifier les unités et les couches de la carte dans les réglages.
- Le risque illustré concerne un retard de plus de 15 minutes. Le vert indique moins de 30 %, l’orange de 30 % à moins de 65 % et le rouge au moins 65 %.

## Historique de Paris-CDG en 2026

| Onglet | Lecture des résultats |
| --- | --- |
| Indicateurs | Six indicateurs et détail par jour et par sens. Les taux portent sur les mouvements éligibles. Une avance donne un écart négatif. |
| Vols | Filtrer par dates, sens, numéro exact, aéroports ou statut. Saisir 756 pour AF 756, puis vérifier la compagnie. Ouvrir la fiche avec le numéro de vol. |
| Carte | Choisir le jour et le sens. Sélectionner une liaison sur la carte ou dans la liste. Les lignes sont schématiques. Les trajets sans coordonnées restent dans la liste. |
| Prédiction | Saisir un scénario, avec ou sans historique. L’heure de décision dépend de l’horizon du modèle. La classe et la durée proviennent de deux modèles distincts. |
| Météo | Choisir une journée UTC, puis une heure. Distinguer une heure sans mouvement, une observation manquante et une mesure égale à zéro. La visibilité est facultative. |

Les filtres sont propres à chaque onglet et se réinitialisent en changeant de vue. Les dates AF-KLM et les journées UTC peuvent différer. Le seuil de retard est strictement supérieur à 15 minutes. Un tiret indique une valeur indisponible.

Pour une prédiction, compter uniquement les mouvements éligibles du même trajet orienté dont les horaires prévu, réel et de traitement Silver précèdent la décision et la coupure éventuelle du modèle. Le formulaire ne vérifie pas la provenance des statistiques saisies. Ne pas utiliser les totaux de fin de journée pour reconstituer une décision prise plus tôt.

## Vérifications prévues

Depuis `apps/web`, les commandes suivantes contrôlent les fonctions TypeScript, les types et la compilation. Les tests Node utilisent des données locales et des réponses simulées.

```sh
npm test
npm run typecheck
npm run build
```

Ces contrôles ne couvrent pas le rendu React ni le routage HTTP. Sur l’environnement de test, vérifier ensuite les points suivants.

- Tester la démo sans API, puis la connexion, la déconnexion, le rafraîchissement et le retour à la démo.
- Contrôler une période vide, une période inversée, la pagination et un vol annulé.
- Vérifier les trajets hors carte, une observation incomplète et le passage de minuit UTC.
- Vérifier un scénario sans historique, une erreur de validation et un modèle indisponible.
- Contrôler la navigation clavier, la fermeture de la fiche avec Échap et le défilement sur mobile.

## Export statique

Le build produit `out/`. Servir les fichiers à la racine du site, avec résolution de `/historique` vers `/historique.html` lors d’un accès direct. Préserver les ressources générées par Next.js. Les chemins `/api/` doivent être traités avant toute règle de repli HTML.

Les attributions cartographiques et licences figurent dans `public/credits.html`.
