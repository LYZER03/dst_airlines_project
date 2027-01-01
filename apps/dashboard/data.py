import json
import os

import pandas as pd

from apps.dashboard.demo import build_display_targets, generate_demo_data
from ml.v1.features import map_columns
from ml.v1.inference import load_classifier
from shared.config import METRICS_PATH
from shared.database import get_postgres_engine


def load_data():
    try:
        engine = get_postgres_engine()
        with engine.connect() as conn:
            df = pd.read_sql("SELECT * FROM gold_ml_features;", conn)
        print(f"{len(df):,} vols chargés depuis PostgreSQL")
        if df.empty:
            raise ValueError("Table Gold vide")
        return df
    except Exception as e:
        print(f"BDD indisponible ({e}) : données de démonstration")
        return generate_demo_data()


def load_metrics():
    if os.path.exists(METRICS_PATH):
        with open(METRICS_PATH) as f:
            return json.load(f)
    return None


def prepare_display(frame):
    df = frame.copy()
    columns = map_columns(df)
    if columns["ts"]:
        df[columns["ts"]] = pd.to_datetime(df[columns["ts"]])
    if columns["delay"] and "is_delayed_15" in df:
        df["is_delayed"] = df["is_delayed_15"].astype(int)
        df["delay_min"] = df[columns["delay"]]
        return df, columns, "Gold"
    return build_display_targets(df, columns), columns, "Démo"


df, C, source = prepare_display(load_data())
model, meta = load_classifier()
metrics = load_metrics()
