"""Pipeline Gold 2026 sur les copies de test. Lancement par python -m pipelines.batch.gold.build_gold.

--bilan-p1 attend un fichier JSON validé indépendamment du lot Silver à lire.
Format par date ISO : {"2026-12-21": {"arrival": 350, "departure": 360}} (exemple fictif).
--horizon-minutes est obligatoire. --history-cutoff fige les historiques avant
un instant ISO avec fuseau. Sans coupure, les historiques évoluent dans le temps.
Par défaut, seule la copie MongoDB locale est lue, sans connexion PostgreSQL.
--execute-test requiert le schéma déjà installé dans dst_gold_test, un port
local DST_GOLD_TEST_PORT explicite et les paramètres d'authentification libpq.
"""

import argparse
import json
import os
import sys
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import psycopg2
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from .aggregations import build_aggregations
from .extract import extract_day
from .features import build_features
from .load import TEST_DATABASE, load_gold
from .quality import _reference


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Clé répétée dans le bilan P1")
        result[key] = value
    return result


def read_reference(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_pairs)
    if not isinstance(data, dict) or not all(isinstance(v, dict) for v in data.values()):
        raise ValueError("Bilan P1 attendu par date et direction")
    _reference(data)
    return data


def _connect_test():
    port = os.environ.get("DST_GOLD_TEST_PORT", "")
    if not port.isdecimal() or not 1 <= int(port) <= 65535:
        raise ValueError("Port local DST_GOLD_TEST_PORT absent ou invalide")
    return psycopg2.connect(
        host="127.0.0.1", hostaddr="127.0.0.1", port=int(port),
        dbname=TEST_DATABASE, connect_timeout=5, application_name="dst_gold_test",
    )


def build_gold(expected_by_day, *, horizon_minutes, history_cutoff_utc=None, execute_test=False, simulated_lag_minutes=None):
    """Traiter le périmètre complet en une seule fois, y compris les jours non consécutifs."""
    if simulated_lag_minutes is not None and (
        type(simulated_lag_minutes) is not int or simulated_lag_minutes < 0
    ):
        raise ValueError("Délai simulé invalide")
    if not isinstance(execute_test, bool):
        raise ValueError("Mode d'exécution invalide")
    if type(horizon_minutes) is not int or horizon_minutes < 0:
        raise ValueError("Horizon entier positif ou nul requis")
    if history_cutoff_utc is not None:
        if not isinstance(history_cutoff_utc, datetime) or history_cutoff_utc.utcoffset() is None:
            raise ValueError("Coupure avec fuseau horaire obligatoire")
        history_cutoff_utc = history_cutoff_utc.astimezone(UTC)
    _reference(expected_by_day)
    rows = []
    with MongoClient(
        "mongodb://127.0.0.1:27018/?directConnection=true",
        serverSelectionTimeoutMS=5000, tz_aware=True,
    ) as client:
        db = client["dst_silver_test"]
        for day in sorted(expected_by_day):
            rows.extend(extract_day(db, day, expected_counts=expected_by_day[day]))

    # L'historique et les heures UTC doivent couvrir toutes les journées ensemble.
    settings = dict(horizon_minutes=horizon_minutes, history_cutoff_utc=history_cutoff_utc)
    settings["simulated_lag_minutes"] = simulated_lag_minutes
    features = build_features(rows, **settings)
    aggregates = build_aggregations(rows)
    options = dict(expected_by_day=expected_by_day, **settings)
    # load_gold appelle validate_gold avant toute écriture, y compris en simulation.
    if execute_test:
        with closing(_connect_test()) as connection:
            report = load_gold(
                rows, features, aggregates, connection=connection, execute=True, **options
            )
    else:
        report = load_gold(rows, features, aggregates, **options)
    return {
        **report,
        "days": len(expected_by_day),
        "history_mode": "strict" if simulated_lag_minutes is None else "simulated",
        "simulated_lag_minutes": simulated_lag_minutes,
        "horizon_minutes": horizon_minutes,
        "history_cutoff_utc": history_cutoff_utc.isoformat() if history_cutoff_utc else None,
        "aggregate_counts": {name: len(records) for name, records in aggregates.items()},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--bilan-p1", type=Path, required=True)
    parser.add_argument("--horizon-minutes", type=int, required=True)
    parser.add_argument("--history-cutoff", type=datetime.fromisoformat)
    parser.add_argument(
        "--simulated-lag-minutes", type=int,
        help="Simulation rétrospective du délai de publication après l'événement réel",
    )
    parser.add_argument("--execute-test", action="store_true", help="Écrire dans dst_gold_test")
    args = parser.parse_args(argv)
    try:
        report = build_gold(
            read_reference(args.bilan_p1),
            horizon_minutes=args.horizon_minutes,
            history_cutoff_utc=args.history_cutoff,
            execute_test=args.execute_test,
            simulated_lag_minutes=args.simulated_lag_minutes,
        )
    except (PyMongoError, psycopg2.Error) as error:
        print(f"Erreur de base de données : {type(error).__name__}", file=sys.stderr)
        return 1
    except (ValueError, OSError, KeyError, TypeError, OverflowError) as error:
        print(f"Gold interrompu : {error}", file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
