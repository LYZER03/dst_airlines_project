# DST Airlines • Frontend Next.js

Carte interactive de 18 vols européens simulés. Le numéro de vol, la compagnie, le trajet, le cap, l’altitude, la vitesse, l’arrivée estimée et le risque de retard figurent dans la fiche de chaque avion. Le projet peut fonctionner indépendamment du dashboard Dash et du backend FastAPI.

## Lancement

Utiliser Node.js 22.18 ou ultérieur et npm. Depuis la racine du dépôt, exécuter les commandes suivantes.

```sh
cd frontend
npm ci
npm run dev
```

Ouvrir http://localhost:3000. Pour utiliser un autre port, lancer `npm run dev -- --port 3001`.

## Fonctionnement

- Cliquer sur un avion ou ouvrir la liste des vols. La touche `/` place le curseur dans la recherche. Les flèches et Entrée permettent de sélectionner un résultat.
- Utiliser la molette, le pincement ou les boutons pour zoomer. « Suivre le vol » centre la carte sur l’avion. Déplacer la carte interrompt le suivi.
- Le menu Simulation permet de mettre les vols en pause ou de changer la vitesse. Les horaires sont en UTC. La simulation démarre à 5× et chaque trajet recommence après son arrivée.
- Les réglages permettent de changer les unités, masquer les noms et le relief ou afficher les numéros de vol.
- Pour cette démonstration, les risques sont fixes. Le vert correspond à moins de 30 %, l’orange à une valeur de 30 % à moins de 65 % et le rouge à partir de 65 %. Les probabilités illustrent un retard d’au moins 15 minutes. Aucune donnée opérationnelle ni prédiction réelle n’est utilisée.

## Structure et évolutions

| Dossier | Responsabilité |
| --- | --- |
| app | Pages App Router, métadonnées et styles |
| components | Interface React, horloge de simulation, carte Canvas et panneau de vol |
| lib/flights.ts | Jeu de démonstration, trajectoires, calcul du cap et recherche |
| lib/cartography.ts | Projection et dessin des couches cartographiques |
| public | Cartographie locale, police, illustrations, licences et crédits |
| tests | Tests de la simulation et de la recherche |

Pour une future connexion à FastAPI, remplacer les instantanés simulés par une source de positions horodatées et de prédictions par vol. Prévoir des états distincts pour les données absentes ou périmées. Conserver les secrets et les accès aux bases de données côté serveur.

## Vérification et déploiement

```sh
npm test
npm run typecheck
npm run build
```

La commande de build produit un export statique dans `out/`. Servir ce répertoire à la racine d’un site HTTP. Les modules Node et les fichiers générés sont exclus de Git.

Les attributions cartographiques et les licences sont disponibles dans `public/credits.html`.
