"""Chargement générique des données Bronze dans MongoDB."""

from datetime import datetime, timezone

from pymongo import UpdateOne

from shared.database import get_mongo_db
from shared.logger import get_logger


logger = get_logger(__name__)


def create_unique_index(
    collection_name: str,
    unique_fields: list[str]
):
    """Crée un index unique sur une collection."""

    db = get_mongo_db()
    collection = db[collection_name]

    index_fields = [
        (field, 1)
        for field in unique_fields
    ]

    index_name = "unique_" + "_".join(unique_fields)

    collection.create_index(
        index_fields,
        unique=True,
        name=index_name
    )

    logger.info(
        "Index unique disponible : %s",
        index_name
    )


def bulk_upsert(
    collection_name: str,
    documents: list[dict],
    unique_fields: list[str]
) -> dict:
    """Insère ou actualise les données sans créer de doublons."""

    if not documents:
        logger.warning("Aucun document à charger")

        return {
            "inserted": 0,
            "matched": 0,
            "modified": 0
        }

    if not unique_fields:
        raise ValueError("Clé d'unicité obligatoire")

    db = get_mongo_db()
    collection = db[collection_name]

    operations = []

    now = datetime.now(timezone.utc)

    for document in documents:

        if any(
            document.get(field) in (None, "")
            for field in unique_fields
        ):
            raise ValueError(
                "Champ obligatoire absent de la clé unique"
            )

        filter_query = {
            field: document[field]
            for field in unique_fields
        }

        operations.append(
            UpdateOne(
                filter_query,
                {
                    "$set": document,
                    "$setOnInsert": {
                        "ingestion_timestamp": now
                    }
                },
                upsert=True
            )
        )

    result = collection.bulk_write(
        operations,
        ordered=False
    )

    stats = {
        "inserted": result.upserted_count,
        "matched": result.matched_count,
        "modified": result.modified_count
    }

    logger.info(
        "%s | Insérés : %s | Existants : %s | Modifiés : %s",
        collection_name,
        stats["inserted"],
        stats["matched"],
        stats["modified"]
    )

    return stats