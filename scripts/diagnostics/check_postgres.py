"""Lecture de la table historique 2025. Pour CDG 2026, utiliser scripts.gold."""

import pandas as pd
from sqlalchemy import create_engine

from shared.config import POSTGRES_URI


def main():
    engine = create_engine(POSTGRES_URI)

    query = "SELECT * FROM gold_ml_features;"

    df = pd.read_sql(query, engine)
    df.head(5)


if __name__ == "__main__":
    main()
