"""Connexion au serveur Kafka local réservé au rejeu de test."""

import os
from contextlib import closing

from .contracts import TOPIC


def local_broker():
    port = os.getenv("DST_KAFKA_TEST_PORT", "")
    if not port.isascii() or not port.isdecimal() or len(port) > 5 or not 1 <= int(port) <= 65535:
        return None
    return f"127.0.0.1:{int(port)}"


def topic_exists(broker):
    from kafka.admin import KafkaAdminClient

    with closing(KafkaAdminClient(bootstrap_servers=[broker], request_timeout_ms=15000)) as admin:
        return TOPIC in admin.list_topics()
