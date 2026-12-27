# Connexion aux services V2

Le composant `HistorySession` utilise une instance de `createApi` et garde le JWT
en mémoire. Une réponse 401 de la session active ferme la vue privée.
La déconnexion efface le jeton du navigateur sans le révoquer côté serveur.
Après actualisation, une nouvelle connexion est nécessaire.
Le serveur vérifie le JWT. Le client ne déduit aucun droit du rôle affiché.

## Routage requis avant les essais

L’export statique ne relaie aucune requête. Configurer le serveur HTTP du site
pour transmettre les requêtes vers les deux services en retirant le préfixe.

| Chemin navigateur | Service | Chemin transmis |
| --- | --- | --- |
| /api/backend/login | Backend | /login |
| /api/backend/users/me | Backend | /users/me |
| /api/backend/v2/* | Backend | /v2/* |
| /api/prediction/v2/* | Prédiction | /v2/* |

Conserver méthode, paramètres, corps JSON et en-tête Authorization. Utiliser
HTTPS hors développement local. Ne pas journaliser les identifiants ou jetons.
Ne pas mettre en cache les réponses privées. Les deux services doivent vérifier
les JWT avec la même configuration serveur. Aucun secret dans le bundle.
Le mode démonstration reste autonome.

La météo et le trafic utilisent UTC. Les autres filtres de dates suivent
la journée AF-KLM. Le retard dépasse strictement 15 minutes. Les taux sont
des fractions. Les types TypeScript décrivent les réponses.
Le client vérifie certains champs à l’exécution, notamment le jeton, les
pages de statistiques, la météo et la cohérence des modèles.

## Routes utilisées

| Vue | Service | Requêtes |
| --- | --- | --- |
| Connexion | Backend | POST /login |
| Indicateurs | Backend | GET /v2/stats/overview et /v2/stats/daily |
| Vols | Backend | GET /v2/flights et /v2/flights/{movement_id} |
| Carte | Backend | GET /v2/stats/daily et /v2/stats/routes |
| Prédiction | Prédiction | GET /v2/model/info puis POST /v2/predict |
| Météo | Backend | GET /v2/weather?day=AAAA-MM-JJ |

Le client expose aussi GET /users/me et GET /v2/stats/traffic. Les vues
actuelles ne les appellent pas. Les observations météo sont chargées pour
la journée entière, puis sélectionnées localement.

## Diagnostic des essais

- Une réponse 404 ou 405 sur la connexion invite à contrôler le relais HTTP et le préfixe.
- Une réponse HTML à la place du JSON peut provenir du repli vers une page statique.
- Une réponse 422 invite à vérifier les paramètres et l’horizon du modèle.
- Après une réponse 429, attendre avant une nouvelle tentative de connexion.
- En cas de 503, identifier le service concerné et vérifier sa configuration de test.
- Le client limite chaque requête à 20 secondes et ne relance pas automatiquement les envois.
