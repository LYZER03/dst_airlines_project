"""Gestion centralisée des connexions aux bases de données."""

from functools import lru_cache

from pymongo import MongoClient
from pymongo.database import Database
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from shared.config import MONGO_URI, MONGO_DB, POSTGRES_URI


# ==========================================
# MONGODB
# ==========================================

@lru_cache(maxsize=1)
def get_mongo_client() -> MongoClient:
    """Retourne un client MongoDB partagé par processus."""

    return MongoClient(
        MONGO_URI,
        serverSelectionTimeoutMS=5000,
        connectTimeoutMS=5000,
    )


def get_mongo_db() -> Database:
    """Retourne la base de données MongoDB."""

    return get_mongo_client()[MONGO_DB]


# ==========================================
# POSTGRESQL
# ==========================================

@lru_cache(maxsize=1)
def get_postgres_engine() -> Engine:
    """Retourne un moteur SQLAlchemy partagé par processus."""

    return create_engine(
        POSTGRES_URI,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        connect_args={"connect_timeout": 5},
    )