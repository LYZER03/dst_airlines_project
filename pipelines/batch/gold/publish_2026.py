"""Initial CDG Gold publication. Default: read MongoDB only. No replacement of existing lots."""

import argparse
import hashlib
import json
import os
from collections import Counter
from contextlib import closing
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import psycopg2
from pymongo import MongoClient

from ..silver.flights import KEY
from ..silver.publish_2026 import DATABASE, HOST, SCOPE
from ..silver.quality import validate
from ..silver.transform_silver import AF, COLLECTION, checked_schedules
from .aggregations import build_aggregations
from .extract import _movement
from .features import build_features
from .load import COLUMNS, CONFLICT, FEATURES, MOVEMENTS, _upsert
from .quality import validate_gold

DB = "dst_db"
USER = "dst_gold_writer"
PASSFILE = Path("/home/ubuntu/dst_secrets/gold_prod/gold_writer.pgpass")


def read_silver(db):
    if db.name != DATABASE or db.client.address != HOST:
        raise ValueError("Source Silver de production incorrecte")
    days = set(db.bronze_schedules.distinct("target_date_str", SCOPE))
    if not days or days != set(db[COLLECTION].distinct("target_date_str", SCOPE)):
        raise ValueError("Journées Bronze et Silver différentes ou absentes")
    expected = {}
    movements = []
    for day in sorted(days):
        bronze = checked_schedules(db, day, {k: 1 for k in KEY})
        docs = list(db[COLLECTION].find({**AF, "target_date_str": day}))
        validate(docs, [tuple(d[k] for k in KEY) + (d["_id"],) for d in bronze])
        expected[day] = dict(Counter(d["direction"] for d in bronze))
        movements.extend(_movement(doc, date.fromisoformat(day)) for doc in docs)
    return sorted(movements, key=lambda row: row["bronze_id"]), expected


def build_plan(rows, expected):
    features = build_features(rows, horizon_minutes=60)
    aggregates = build_aggregations(rows)
    report = validate_gold(rows, features, aggregates, expected_by_day=expected, horizon_minutes=60)
    tables = {MOVEMENTS: rows, FEATURES: features, **aggregates}
    digest = hashlib.sha256()
    for table, records in tables.items():
        digest.update(table.encode())
        items = sorted(records.items()) if table == FEATURES else records
        for item in items:
            digest.update(json.dumps(item, sort_keys=True, default=str, allow_nan=False).encode())
            digest.update(b"\n")
    return tables, dict(quality=report, days=len(expected), history_mode="strict",
                        horizon_minutes=60, counts={k: len(v) for k, v in tables.items()},
                        sha256=digest.hexdigest())


def verify(cur, table, rows):
    columns = COLUMNS[table]
    indexes = [columns.index(k) for k in CONFLICT[table]]
    expected = {tuple(row[k] for k in CONFLICT[table]): row for row in rows}
    if len(expected) != len(rows):
        raise ValueError(f"Clé dupliquée dans {table}")
    cur.execute(f"SELECT {', '.join(columns)} FROM dst_gold.{table}")
    for values in cur:
        row = expected.pop(tuple(values[i] for i in indexes), None)
        if row is None:
            raise ValueError(f"Clé inattendue dans {table}")
        for column, actual in zip(columns, values, strict=True):
            wanted = row[column]
            if column == "prior_route_delay_rate" and wanted is not None:
                wanted = Decimal(str(wanted)).quantize(Decimal("0.0000001"), rounding=ROUND_HALF_UP)
            if actual != wanted:
                raise ValueError(f"Contenu différent dans {table}.{column}")
    if expected:
        raise ValueError(f"Lignes absentes dans {table}")


def apply_once(cur, tables):
    cur.execute("SELECT current_database(), current_user, session_user, inet_server_port()")
    if cur.fetchone() != (DB, USER, USER, 5432):
        raise ValueError("Base ou rôle PostgreSQL incorrect")
    cur.execute("SET LOCAL TIME ZONE 'UTC'")
    cur.execute("SET LOCAL lock_timeout = '5s'")
    cur.execute("SET LOCAL statement_timeout = '120s'")
    names = ", ".join(f"dst_gold.{table}" for table in COLUMNS)
    cur.execute(f"LOCK TABLE {names} IN SHARE ROW EXCLUSIVE MODE")
    counts = {}
    for table in COLUMNS:
        cur.execute(f"SELECT count(*) FROM dst_gold.{table}")
        counts[table] = cur.fetchone()[0]
    existing = any(counts.values())
    if existing and counts != {k: len(v) for k, v in tables.items()}:
        raise ValueError("Lot Gold existant différent, aucune modification")

    # The lock guarantees the shared upsert helper only sees empty tables on first load.
    if not existing:
        _upsert(cur, MOVEMENTS, tables[MOVEMENTS])
    verify(cur, MOVEMENTS, tables[MOVEMENTS])
    cur.execute("SELECT bronze_id, movement_id FROM dst_gold.gold_movements")
    ids = dict(cur.fetchall())
    for table in COLUMNS:
        if table == MOVEMENTS:
            continue
        rows = tables[table]
        if table == FEATURES:
            rows = [dict(data, movement_id=ids[uid]) for uid, data in rows.items()]
        if not existing:
            _upsert(cur, table, rows)
        verify(cur, table, rows)
    cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
    return "UNCHANGED" if existing else "PUBLISHED"


def run(db, publish=None):
    tables, report = build_plan(*read_silver(db))
    if publish is None:
        return dict(report, status="DRY_RUN")
    if publish != report["sha256"]:
        raise ValueError("Empreinte du lot Gold incorrecte")
    if any(os.getenv(key) for key in ("PGPASSWORD", "PGSERVICE", "PGHOSTADDR", "PGOPTIONS")):
        raise ValueError("Configuration PostgreSQL ambiante interdite")
    with closing(psycopg2.connect(
        host="127.0.0.1", hostaddr="127.0.0.1", port=5432, dbname=DB, user=USER,
        passfile=str(PASSFILE), connect_timeout=5, application_name="dst_gold_initial_2026"
    )) as conn:
        with conn, conn.cursor() as cur:
            status = apply_once(cur, tables)
    return dict(report, status=status)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--publish", metavar="SHA256")
    args = parser.parse_args()
    with MongoClient(*HOST, directConnection=True, serverSelectionTimeoutMS=5000) as client:
        client.admin.command("ping")
        print(json.dumps(run(client[DATABASE], args.publish), indent=2))


if __name__ == "__main__":
    main()
