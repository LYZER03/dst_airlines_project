#!/usr/bin/env bash

set -euo pipefail

# Récupération de la journée précédente en UTC
YESTERDAY=$(date -u -d yesterday +%F)

exec bash "$(dirname "$0")/run.sh" \
    ingestion_bronze \
    --date "$YESTERDAY"