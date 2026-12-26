import pandas as pd
import pytest
from sqlalchemy import create_engine

from ml.export_gold import export_gold


@pytest.fixture
def database():
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE gold_ml_features (flight TEXT, delay INTEGER)")
    yield engine
    engine.dispose()


def test_empty(database, tmp_path):
    with pytest.raises(ValueError, match="vide"):
        export_gold(database, tmp_path)
    assert not list(tmp_path.iterdir())


def test_snapshot(database, tmp_path):
    with database.begin() as conn:
        conn.exec_driver_sql("INSERT INTO gold_ml_features VALUES ('AF1', 12), ('AF2', NULL)")
    target = export_gold(database, tmp_path)
    assert target.match("gold_ml_features_????-??-??.parquet")
    df = pd.read_parquet(target)
    assert df.flight.tolist() == ["AF1", "AF2"]
    assert df.delay[0] == 12 and pd.isna(df.delay[1])
    with pytest.raises(FileExistsError):
        export_gold(database, tmp_path)
    assert list(tmp_path.iterdir()) == [target]


def test_incomplete(database, tmp_path, monkeypatch):
    with database.begin() as conn:
        conn.exec_driver_sql("INSERT INTO gold_ml_features VALUES ('AF1', 12)")
    monkeypatch.setattr(pd.DataFrame, "to_parquet", lambda *a, **kw: None)
    with pytest.raises(FileNotFoundError):
        export_gold(database, tmp_path)
    assert not list(tmp_path.iterdir())
