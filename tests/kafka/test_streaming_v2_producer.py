import os
from unittest.mock import Mock, call, patch

import pytest

from pipelines.streaming.v2 import producer

ARGS = ["--start-date", "2026-07-14", "--end-date", "2026-07-15", "--horizon-minutes", "60"]
PUBLISH = [*ARGS, "--publish-test"]


@pytest.fixture
def offline():
    env = {"DST_ENV": "test", "DST_KAFKA_PUBLISH_ENABLED": "1", "DST_KAFKA_TEST_PORT": "9092"}
    with (
        patch.dict(os.environ, env, clear=True),
        patch.object(producer, "extract_events") as read,
        patch.object(producer, "encode") as encode,
        patch.object(producer, "_producer") as factory,
    ):
        read.return_value = [1, 2]
        encode.side_effect = [(b"a", b"first"), (b"b", b"second")]
        yield read, encode, factory


def test_default_is_offline(offline):
    read, _, factory = offline
    assert producer.main(ARGS) == 0
    read.assert_not_called()
    factory.assert_not_called()


def test_validation_never_opens_kafka(offline):
    _, encode, factory = offline
    assert producer.main([*ARGS, "--validate-test"]) == 0
    assert encode.call_count == 2
    factory.assert_not_called()


@pytest.mark.parametrize(
    "key,value",
    [
        ("DST_ENV", "production"),
        ("DST_PRODUCTION_ENABLED", "1"),
        ("DST_KAFKA_PUBLISH_ENABLED", "0"),
        ("DST_KAFKA_TEST_PORT", "65536"),
        ("DST_KAFKA_TEST_PORT", ""),
    ],
)
def test_guards(offline, key, value):
    read, _, factory = offline
    os.environ[key] = value
    assert producer.main(PUBLISH) == 1
    read.assert_not_called()
    factory.assert_not_called()


def test_all_validated_before_send(offline):
    _, encode, factory = offline
    encode.side_effect = [(b"a", b"first"), ValueError("invalid")]
    assert producer.main(PUBLISH) == 1
    factory.assert_not_called()


def test_empty(offline):
    read, _, factory = offline
    read.return_value = []
    assert producer.main(PUBLISH) == 0
    factory.assert_not_called()


def test_order_and_acknowledgements(offline):
    _, _, factory = offline
    client = factory.return_value
    assert producer.main(PUBLISH) == 0
    factory.assert_called_once_with("127.0.0.1:9092")
    assert client.mock_calls == [
        call.send(producer.TOPIC, partition=0, key=b"a", value=b"first"),
        call.send().get(timeout=30),
        call.send(producer.TOPIC, partition=0, key=b"b", value=b"second"),
        call.send().get(timeout=30),
        call.close(timeout=5),
    ]


def test_failed_ack_stops_batch(offline, capsys):
    client = offline[2].return_value
    client.send.return_value.get.side_effect = TimeoutError("private details")
    assert producer.main(PUBLISH) == 1
    client.send.assert_called_once()
    client.close.assert_called_once()
    assert "private details" not in capsys.readouterr().err


def test_missing_topic():
    admin = Mock()
    admin.list_topics.return_value = []
    with (
        patch("kafka.admin.KafkaAdminClient", return_value=admin),
        patch("kafka.KafkaProducer") as create,
        pytest.raises(producer.ReplayError),
    ):
        producer._producer("127.0.0.1:9092")
    admin.close.assert_called_once()
    create.assert_not_called()


def test_exclusive_modes(offline):
    with pytest.raises(SystemExit):
        producer.parse_args([*PUBLISH, "--validate-test"])
    offline[0].assert_not_called()
