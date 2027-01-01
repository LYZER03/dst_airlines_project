"""Consommation bornée du rejeu CDG. Aucun service contacté par défaut."""

import argparse
import os
import re
import sys
from contextlib import closing

from .broker import local_broker, topic_exists
from .contracts import TOPIC, decode
from .prediction_client import PredictionClient
from .storage import open_store


def _settings():
    if os.getenv("DST_ENV") != "test" or os.getenv("DST_PRODUCTION_ENABLED", "0") != "0":
        raise ValueError("Environnement de test requis")
    if (
        os.getenv("DST_KAFKA_CONSUME_ENABLED") != "1"
        or os.getenv("DST_STREAMING_WRITE_ENABLED") != "1"
    ):
        raise ValueError("Lecture Kafka et écriture PostgreSQL à activer explicitement")
    broker = local_broker()
    if broker is None:
        raise ValueError("Port Kafka de test invalide")
    archive = os.getenv("DST_STREAMING_ARCHIVE_ID", "")
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z_[0-9a-f]{32}", archive):
        raise ValueError("Archive P3 invalide")
    return broker, "dst-cdg-replay-v2-" + archive


def _consumer(broker, group):
    from kafka import KafkaConsumer

    if not topic_exists(broker):
        raise RuntimeError("Topic de test absent")
    return KafkaConsumer(
        TOPIC,
        bootstrap_servers=[broker],
        client_id="dst-cdg-consumer-v2",
        group_id=group,
        enable_auto_commit=False,
        allow_auto_create_topics=False,
        auto_offset_reset="earliest",
        max_poll_records=1,
        max_poll_interval_ms=600000,
        isolation_level="read_committed",
    )


def _single_record(batch):
    records = [
        (topic_partition, record) for topic_partition, rows in batch.items() for record in rows
    ]
    if not records:
        return None
    if len(records) != 1:
        raise RuntimeError("Un seul message attendu par lecture")
    topic_partition, record = records[0]
    if (
        topic_partition.topic != TOPIC
        or record.topic != TOPIC
        or topic_partition.partition != 0
        or record.partition != topic_partition.partition
        or record.offset < 0
    ):
        raise ValueError("Origine Kafka inattendue")
    return topic_partition, record


def consume(consumer, client, store, *, limit, idle_seconds):
    try:
        from kafka import OffsetAndMetadata
    except ImportError:
        from kafka.structs import OffsetAndMetadata

    inserted = duplicates = 0
    while inserted + duplicates < limit:
        batch = consumer.poll(timeout_ms=idle_seconds * 1000, max_records=1)
        message = _single_record(batch)
        if message is None:
            break
        topic_partition, record = message
        stage = "décodage"
        try:
            next_offset = OffsetAndMetadata(record.offset + 1, "", -1)
            event = decode(record.key, record.value)
            stage = "prédiction"
            prediction = client.predict(event)
            stage = "stockage"
            saved = store.save(event, prediction)
            if type(saved) is not bool:
                raise RuntimeError("Écriture PostgreSQL non confirmée")
            stage = "confirmation Kafka"
            consumer.commit(offsets={topic_partition: next_offset})
        except Exception:
            print(
                f"Échec {stage} | partition={topic_partition.partition} | offset={record.offset} "
                f"| confirmations précédentes={inserted + duplicates}",
                file=sys.stderr,
            )
            raise
        if saved:
            inserted += 1
        else:
            duplicates += 1
    return inserted, duplicates


def run(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--consume-test", action="store_true")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--idle-seconds", type=int, default=15)
    args = parser.parse_args(argv)
    if not 1 <= args.limit <= 50000 or not 1 <= args.idle_seconds <= 300:
        parser.error("Limite de 1 à 50000 messages et attente de 1 à 300 secondes")
    if not args.consume_test:
        print(f"SIMULATION hors ligne | topic={TOPIC} | limite={args.limit} | aucun accès")
        return
    broker, group = _settings()
    with PredictionClient() as client, open_store() as store:
        with closing(_consumer(broker, group)) as consumer:
            inserted, duplicates = consume(
                consumer, client, store, limit=args.limit, idle_seconds=args.idle_seconds
            )
    print(f"Offsets confirmés={inserted + duplicates} | ajouts={inserted} | doublons={duplicates}")


def main(argv=None):
    try:
        run(argv)
    except KeyboardInterrupt:
        return 130
    except Exception as error:
        print(f"Consommation interrompue ({type(error).__name__}).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
