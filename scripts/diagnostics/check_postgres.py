import pandas as pd
from sqlalchemy import create_engine

from shared.config import POSTGRES_URI
engine = create_engine(POSTGRES_URI)

query = "SELECT * FROM gold_ml_features;"

df = pd.read_sql(query, engine)
df.head(5)

