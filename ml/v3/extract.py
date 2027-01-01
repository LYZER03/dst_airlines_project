"""Read-only production extraction and retrospective time split, UTC."""

import os
from contextlib import closing
from pathlib import Path

import pandas as pd
import psycopg2

from ml.v2.extract import QUERY, prepare_dataset

VERSION = "2026.1-h60-rolling"
READER = "dst_ml_reader"
PASSFILE = Path("/home/ubuntu/dst_secrets/gold_prod/ml_reader.pgpass")
CATEGORIES = ("direction", "departure_airport", "arrival_airport")
FEATURES = (*CATEGORIES, "scheduled_hour_utc", "scheduled_isodow_utc", "scheduled_month_utc")
VALIDATION = pd.Timestamp("2026-08-01T00:00:00Z")
TEST = pd.Timestamp("2026-12-01T00:00:00Z")


def extract():
    if any(os.getenv(k) for k in ("PGHOSTADDR", "PGPASSWORD", "PGSERVICE", "PGOPTIONS")):
        raise ValueError("Unexpected PostgreSQL environment override")
    with closing(
        psycopg2.connect(
            host="127.0.0.1",
            hostaddr="127.0.0.1",
            port=5432,
            dbname="dst_db",
            user=READER,
            passfile=str(PASSFILE),
            connect_timeout=5,
            application_name="dst_ml_v3_readonly",
        )
    ) as conn:
        conn.set_session(readonly=True)
        with conn.cursor() as cur:
            cur.execute(
                "SELECT current_database(), current_user, session_user, "
                "current_setting('transaction_read_only'), inet_server_port()"
            )
            if cur.fetchone() != ("dst_db", READER, READER, "on", 5432):
                raise ValueError("Unexpected database, role or transaction mode")
            cur.execute("SET LOCAL statement_timeout = '60s'")
            cur.execute(QUERY)
            return pd.DataFrame.from_records(
                cur.fetchall(), columns=[c.name for c in cur.description]
            )


def split(frame):
    data = prepare_dataset(frame, horizon_minutes=60)
    meta = data.metadata
    if not meta.feature_version.eq(VERSION).all():
        raise ValueError("Unexpected Gold version")
    scheduled = meta.scheduled_utc.dt
    for name, expected in zip(
        FEATURES[3:], (scheduled.hour, scheduled.day_of_week + 1, scheduled.month), strict=True
    ):
        if not data.X[name].eq(expected).fillna(False).all():
            raise ValueError(f"Inconsistent UTC feature: {name}")
    decision, actual = meta.decision_utc, meta.actual_utc
    pending = actual > decision
    # Retrospective only: event time, not the later Silver ingestion timestamp.
    masks = {
        "train": pending & (decision < VALIDATION) & (actual < VALIDATION),
        "validation": pending & (decision >= VALIDATION) & (decision < TEST) & (actual < TEST),
        "test": pending & (decision >= TEST),
    }
    parts = {}
    for name, mask in masks.items():
        if not mask.any():
            raise ValueError(f"Empty split: {name}")
        x = data.X.loc[mask, list(FEATURES)].copy()
        for col in CATEGORIES:
            x[col] = x[col].astype("object").where(x[col].notna(), "__MISSING__")
        parts[name] = (x, data.y_class.loc[mask], data.y_minutes.loc[mask])
    report = {
        "version": VERSION,
        "mode": "retrospective",
        "horizon_minutes": 60,
        "validation_start": VALIDATION.isoformat(),
        "test_start": TEST.isoformat(),
        "counts": {name: len(batch[0]) for name, batch in parts.items()},
        "already_observed": int((~pending).sum()),
        "excluded_at_cutoff": int(
            (pending & ~masks["train"] & ~masks["validation"] & ~masks["test"]).sum()
        ),
    }
    return parts, report
