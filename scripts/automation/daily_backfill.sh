#!/usr/bin/env bash

set -euo pipefail

# Première date historique à examiner
START_DATE="2026-06-25"

# Exclure J-1, traité par l'ingestion quotidienne
END_DATE=$(date -u -d '2 days ago' +%F)

# Maximum de journées par exécution
LIMIT=8

exec bash "$(dirname "$0")/run.sh" \
    backfill \
    --start-date "$START_DATE" \
    --end-date "$END_DATE" \
    --limit "$LIMIT" \
    "$@"