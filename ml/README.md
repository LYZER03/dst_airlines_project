# Entraînement des modèles

Depuis la racine, préparer [l’environnement Python et la table Gold](../README.md) puis exécuter `python -m ml.train_model`. Le script utilise les mois de janvier à août pour l’entraînement et septembre pour le test. La cible de classification est simulée. Les métriques ne mesurent donc pas la performance sur des retards réels observés.

Le classifieur et le régresseur sont enregistrés dans `ml/models/`. Dash lit aussi `ml/models/model_meta.json` et `ml/model_metrics.json`. Les fichiers .pkl sont exclus de Git. Charger uniquement des artefacts de confiance et redémarrer les services après une mise à jour.

Le pipeline alternatif `python -m ml.ml_pipeline` écrit aux mêmes emplacements et ne reconstruit pas nécessairement les mêmes métadonnées. Sauvegarder les artefacts avant de comparer les variantes. Vérifier la compatibilité des variables d’entrée avec le service de prédiction.

Pour consulter le suivi depuis la racine, lancer `mlflow ui --backend-store-uri sqlite:///mlflow.db`.
