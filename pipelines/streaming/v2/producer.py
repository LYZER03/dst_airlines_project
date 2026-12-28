"""Rejeu ponctuel de Gold vers Kafka. Simulation hors ligne par défaut."""

import argparse
import os
import sys
from contextlib import closing
from datetime import date

from .contracts import TOPIC, encode
from .extract import extract_events


class ReplayError(RuntimeError):
    """Message opérationnel sans données du vol."""


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--start-date", type=date.fromisoformat, required=True)
    parser.add_argument("--end-date", type=date.fromisoformat, required=True)
    parser.add_argument("--horizon-minutes", type=int, required=True)
    parser.add_argument("--limit", type=int, default=5000)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--validate-test", action="store_true")
    modes.add_argument("--publish-test", action="store_true")
    args = parser.parse_args(argv)
    if args.start_date > args.end_date or {args.start_date.year, args.end_date.year} != {2026}:
        parser.error("Période AF-KLM 2026 invalide")
    if args.horizon_minutes < 0 or not 1 <= args.limit <= 50000:
        parser.error("Horizon ou limite invalide")
    return args


def _broker():
    port = os.getenv("DST_KAFKA_TEST_PORT", "")
    if not port.isascii() or not port.isdecimal() or len(port) > 5 or not 1 <= int(port) <= 65535:
        raise ReplayError("Port Kafka de test requis")
    return f"127.0.0.1:{int(port)}"


def _producer(broker):
    from kafka import KafkaProducer
    from kafka.admin import KafkaAdminClient

    with closing(KafkaAdminClient(bootstrap_servers=[broker], request_timeout_ms=15000)) as admin:
        if TOPIC not in admin.list_topics():
            raise ReplayError("Topic de test absent")
    return KafkaProducer(
        bootstrap_servers=[broker],
        client_id="dst-cdg-replay-v2",
        acks="all",
        max_in_flight_requests_per_connection=1,
        max_block_ms=15000,
    )


def publish(broker, messages):
    confirmed = 0
    producer = _producer(broker)
    try:
        for key, value in messages:
            # Une seule partition pour conserver l'ordre de décision de ce lot.
            future = producer.send(TOPIC, partition=0, key=key, value=value)
            future.get(timeout=30)
            confirmed += 1
    except Exception as exc:
        raise ReplayError(
            f"Lot interrompu après {confirmed} confirmations. Livraison du dernier envoi à vérifier."
        ) from exc
    finally:
        producer.close(timeout=5)
    return confirmed


def run(argv=None):
    args = parse_args(argv)
    if not (args.validate_test or args.publish_test):
        print(
            f"SIMULATION hors ligne | {args.start_date} au {args.end_date} | "
            f"horizon={args.horizon_minutes} min | limite={args.limit} | topic={TOPIC}"
        )
        return
    if os.getenv("DST_ENV") != "test" or os.getenv("DST_PRODUCTION_ENABLED", "0") != "0":
        raise ReplayError("Environnement de test explicite requis")
    if args.publish_test and os.getenv("DST_KAFKA_PUBLISH_ENABLED") != "1":
        raise ReplayError("Publication de test non activée")
    broker = _broker() if args.publish_test else None
    events = extract_events(
        args.start_date, args.end_date, horizon_minutes=args.horizon_minutes, limit=args.limit
    )
    messages = [encode(event) for event in events]
    if not messages:
        print("Aucun mouvement éligible. Aucun envoi.")
        return
    if broker is None:
        print(f"Validation Gold | événements={len(messages)} | aucun envoi")
        return
    confirmed = publish(broker, messages)
    print(f"Rejeu terminé | confirmations Kafka={confirmed} | topic={TOPIC}")


def main(argv=None):
    try:
        run(argv)
    except ReplayError as error:
        print(f"Échec du rejeu : {error}", file=sys.stderr)
        return 1
    except Exception as error:
        print(f"Rejeu interrompu ({type(error).__name__}).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
