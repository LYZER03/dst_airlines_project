# Bronze vers Silver 2026

Le DAG manuel `dst_silver_cdg` est créé en pause, sans calendrier ni relance
automatique. Le mode par défaut `simulate` journalise le plan uniquement.
Aucune connexion, aucun export, aucune action sur la collecte.

## Conditions avant exécution sur copie

Attendre la clôture P0 et une autorisation de test. Vérifier la fraîcheur de
la copie Bronze complète et la garder figée, sans autre processus d’écriture.
Le port et le nom de base ne prouvent pas la fraîcheur de la copie.
Ne pas utiliser la base temporaire du lot de 717 observations.

Le worker Linux doit disposer de la racine absolue DST_PROJECT_ROOT et de
son environnement métier .venv. Le mode execute-test de DST_SILVER_MODE
exige DST_ENV=test et DST_PRODUCTION_ENABLED absent ou à zéro.
DST_SILVER_REFERENCE désigne un nouveau fichier JSON absolu dans un dossier
de test existant, accessible ensuite au traitement Gold.

## Déroulement

1. Lire exclusivement dst_silver_test sur 127.0.0.1 port 27018. Sélectionner
   les dates AF-KLM présentes en 2026, y compris les journées non consécutives.
2. Préparer chaque date avec P1 avant toute écriture. Vérifier les correspondances
   OpenSky entre dates. Refuser toute journée existante incomplète ou divergente.
3. Recalculer puis écrire les journées absentes via persist_test. Préserver
   les horodatages des journées conformes. La copie doit rester figée entre les passes.
4. Relire le périmètre via export_reference et créer le bilan P1 sans écrasement.
   Un bilan validé séparément pourra alimenter le paramètre --bilan-p1 de Gold.

Les écritures MongoDB ne sont pas transactionnelles sur tout le lot. En cas
d’interruption, examiner la copie et le fichier de sortie avant toute reprise.
Aucune suppression ou réparation automatique. Les tests utilisent des doublures.
