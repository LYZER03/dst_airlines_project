"""Instantané local de la table Gold pour exploration hors connexion."""

import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import pyarrow.parquet as pq
from sqlalchemy.engine import Engine

from shared.config import ROOT
from shared.database import get_postgres_engine


def export_gold(engine: Engine, directory: Path) -> Path:
    day = datetime.now(timezone.utc).date()
    target = directory / f"gold_ml_features_{day}.parquet"
    if target.exists():
        raise FileExistsError(target)
    with engine.connect() as conn:
        if conn.dialect.name == "postgresql":
            conn.exec_driver_sql("SET TRANSACTION READ ONLY")
        frame = pd.read_sql_query("SELECT * FROM gold_ml_features", conn, coerce_float=False)
    if frame.empty:
        raise ValueError("Table Gold vide, export annulé")
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=directory) as tmp:
        staged = Path(tmp) / target.name
        frame.to_parquet(staged, engine="pyarrow", index=False)
        if pq.read_metadata(staged).num_rows != len(frame):
            raise ValueError("Export Parquet incomplet")
        # Publication atomique sans écraser un autre export concurrent.
        os.link(staged, target)
    return target


if __name__ == "__main__":
    print(export_gold(get_postgres_engine(), ROOT / "data" / "exports"))
