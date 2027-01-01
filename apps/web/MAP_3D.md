# Carte des vols en 3D

Dans `apps/web`, lancer `npm ci` puis `npm run dev` et ouvrir la page d’accueil.

- Sélectionner un vol et choisir **Suivre le vol** pour maintenir la caméra sur l’avion. Déplacer la carte pour quitter le suivi.
- Dans **Carte 3D**, choisir **Bâtiments de CDG** ou **Massif du Mont-Blanc** pour examiner le terrain. La commande de recentrage ramène à la vue Europe.
- Activer **Nuages**, **Vent** et **Précipitations** séparément. La couverture nuageuse apparaît en gris clair, les précipitations en bleu puis turquoise et le vent sous forme de flèches. Une zone sèche peut rester sans couleur.
- Utiliser **Simulation** pour mettre en pause ou accélérer les vols et la météo ensemble. Ces données sont fictives et ne constituent pas des observations météorologiques.
- **Passer en 2D** permet de conserver la carte locale sur les appareils moins puissants. Le repli est automatique si le contexte WebGL ne peut pas être créé ou est perdu.

## Rendu

Le composant client charge MapLibre GL et Three.js à la demande. Le fond local de l’Europe laisse progressivement place aux tuiles en ligne. Le relief s’active au zoom 6,5 si le réglage Relief est coché (exagération verticale ×1,28). Les bâtiments apparaissent au zoom 13 selon la couverture des données.

À partir du zoom 7, un modèle Three.js construit en géométrie procédurale remplace les pictogrammes. Le cap, la position et l’altitude proviennent du simulateur de vols. La taille est amplifiée à distance pour préserver la lisibilité. Le tracé au sol représente la route du vol. Les couches météo sont dessinées sur un canevas transparent à partir des coordonnées de la carte et du temps simulé.

Le détail nécessite un accès à [OpenFreeMap](https://openfreemap.org/) (OpenMapTiles et contributeurs OpenStreetMap) et aux [tuiles d’altitude Terrarium](https://github.com/tilezen/joerd/blob/master/docs/attribution.md). Aucune clé à configurer.

## Vérification

Lancer `npm test`, `npm run typecheck` et `npm run build`. En navigateur, vérifier le suivi, les deux lieux, la pause et la reprise avec le vent actif, puis la bascule 2D.
