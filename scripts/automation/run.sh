#!/usr/bin/env bash

set -euo pipefail
umask 077

cd "$(dirname "$0")/../.."

JOB="${1:?Traitement obligatoire}"
shift

case "$JOB" in
    ingestion_bronze|backfill|backfill_weather) ;;
    *) echo "Traitement interdit"; exit 2 ;;
esac

ENVIRONMENT="${DST_ENV:-test}"
LOCK="${DST_LOCK_FILE:-$HOME/dst_airlines_project/logs/afklm.lock}"

export PYTHONDONTWRITEBYTECODE=1

if [[ -x .venv/bin/python ]]; then
    PYTHON=".venv/bin/python"
elif [[ -x venv/bin/python ]]; then
    PYTHON="venv/bin/python"
else
    echo "Environnement Python introuvable"
    exit 1
fi

case "$ENVIRONMENT" in
    test)
        export PYTHON_DOTENV_DISABLED=1
        export MONGO_URI="mongodb://127.0.0.1:27018/?directConnection=true"
        export MONGO_DB="dst_p0_weather_test"
        ;;
    production)
        export MONGO_URI="mongodb://127.0.0.1:27017/?directConnection=true"
        export MONGO_DB="dst_airlines"
        ;;
    *)
        echo "Environnement invalide"
        exit 2
        ;;
esac

if [[ "$JOB" == "backfill_weather" ]]; then
    EXTRA=()

    if [[ $# -eq 1 && "$1" == "--execute" ]]; then
        EXTRA+=(--execute)
    elif [[ $# -ne 0 ]]; then
        echo "Argument météo invalide"
        exit 2
    fi

    set -- \
        --schedules-db dst_airlines \
        --target-db "$MONGO_DB" \
        --limit 12 \
        "${EXTRA[@]}"
fi

if [[ "${DST_CHECK_ONLY:-0}" == "1" ]]; then
    echo "CONFIGURATION OK"
    echo "Job=$JOB"
    echo "Environment=$ENVIRONMENT"
    echo "Python=$PYTHON"
    echo "Database=$MONGO_DB"
    echo "Lock=$LOCK"
    exit 0
fi

if [[ "$ENVIRONMENT" == "test" ]]; then
    if [[ "$JOB" != "backfill_weather" ]]; then
        echo "AF-KLM interdit en mode test automatique"
        exit 2
    fi

    if [[ " $* " == *" --execute "* ]]; then
        echo "Appels fournisseurs désactivés en test"
        exit 2
    fi

    test "$(docker port dst_mongodb_test 27017/tcp)" \
        = "127.0.0.1:27018"

    test "$(docker inspect dst_mongodb_test \
        --format '{{range .Mounts}}{{if eq .Destination "/data/db"}}{{.Name}}{{end}}{{end}}')" \
        = "dst_mongodb_test_data"
else
    test "${DST_PRODUCTION_ENABLED:-0}" = "1" || {
        echo "Production non autorisée"
        exit 2
    }

    test -f .env || {
        echo "Configuration production absente"
        exit 1
    }

    test "$(docker inspect dst_mongodb \
        --format '{{range .Mounts}}{{if eq .Destination "/data/db"}}{{.Name}}{{end}}{{end}}')" \
        = "${MONGO_VOLUME_NAME:-dst_mongodb_data}"
fi

mkdir -p logs

LOG="logs/${JOB}_${ENVIRONMENT}_$(date -u +%F).log"

exec >>"$LOG" 2>&1

trap 'rc=$?; echo "$(date -u -Is) FIN $JOB code=$rc"' EXIT

echo "========================================"
echo "$(date -u -Is) DEBUT $JOB"
echo "Environment=$ENVIRONMENT"
echo "Database=$MONGO_DB"

if [[ "$ENVIRONMENT" == "production" ]]; then
    test -f "$LOCK" || {
        echo "Verrou introuvable"
        exit 1
    }

    exec 9<"$LOCK"

    flock -w 300 9 || {
        echo "Verrou indisponible après 300 secondes"
        exit 75
    }
fi

find logs \
    -maxdepth 1 \
    -type f \
    -name "${JOB}_${ENVIRONMENT}_????-??-??.log" \
    -mtime +29 \
    -delete

"$PYTHON" -B -u -m "pipelines.batch.$JOB" "$@"
