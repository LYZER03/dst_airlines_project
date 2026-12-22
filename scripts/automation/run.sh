#!/usr/bin/env bash

set -euo pipefail

umask 077

# Racine du projet
cd "$(dirname "$0")/../.."

mkdir -p logs

# Paramètres du traitement
job=$1
shift

# Journalisation
exec >>"logs/${job}_$(date -u +%F).log" 2>&1

trap 'echo "$(date -u -Is) FIN $job code=$?"' EXIT

echo "========================================"
echo "$(date -u -Is) DEBUT $job"
echo "========================================"

# Verrou partagé entre ingestion et backfill
exec 9>logs/afklm.lock

flock -w 300 9 || {
    echo "Verrou indisponible après 300 secondes"
    exit 75
}

# Conservation des logs pendant 30 jours
find logs \
    -maxdepth 1 \
    -type f \
    -name "${job}_????-??-??.log" \
    -mtime +29 \
    -delete

# Exécution Python avec le venv du projet
./venv/bin/python3 -u -m "pipelines.batch.$job" "$@"