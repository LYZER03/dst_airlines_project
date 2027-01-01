import os
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from kafka import TopicPartition

from pipelines.streaming.v2 import consumer

ARCHIVE = "20261228T120000Z_" + "a" * 32
TP = TopicPartition(consumer.TOPIC, 0)
RECORD = SimpleNamespace(topic=consumer.TOPIC, partition=0, offset=41, key=b"k", value=b"v")


@pytest.fixture
def offline():
    env = {
        "DST_ENV": "test",
        "DST_KAFKA_TEST_PORT": "9092",
        "DST_KAFKA_CONSUME_ENABLED": "1",
        "DST_STREAMING_WRITE_ENABLED": "1",
        "DST_STREAMING_ARCHIVE_ID": ARCHIVE,
    }
    with (
        patch.dict(os.environ, env, clear=True),
        patch.object(consumer, "PredictionClient") as client,
        patch.object(consumer, "open_store") as store,
        patch.object(consumer, "_consumer") as factory,
        patch.object(consumer, "decode", return_value="event") as decode,
    ):
        broker = factory.return_value
        broker.poll.side_effect = [{TP: [RECORD]}, {}]
        api = client.return_value.__enter__.return_value
        db = store.return_value.__enter__.return_value
        db.save.return_value = True
        yield SimpleNamespace(
            factory=factory,
            client=client,
            store=store,
            api=api,
            db=db,
            broker=broker,
            decode=decode,
        )


def test_default_offline(offline):
    assert consumer.main([]) == 0
    offline.factory.assert_not_called()
    offline.client.assert_not_called()
    offline.store.assert_not_called()


@pytest.mark.parametrize("saved", [True, False])
def test_sql_before_commit(offline, saved):
    order = []
    offline.db.save.side_effect = lambda *_: order.append("sql") or saved
    offline.broker.commit.side_effect = lambda **_: order.append("commit")
    assert consumer.main(["--consume-test", "--limit", "1"]) == 0
    assert order == ["sql", "commit"]
    offline.factory.assert_called_once_with("127.0.0.1:9092", "dst-cdg-replay-v2-" + ARCHIVE)
    offline.decode.assert_called_once_with(b"k", b"v")
    offline.api.predict.assert_called_once_with("event")
    offline.db.save.assert_called_once_with("event", offline.api.predict.return_value)
    offline.broker.poll.assert_called_once_with(timeout_ms=15000, max_records=1)
    offsets = offline.broker.commit.call_args.kwargs["offsets"]
    assert list(offsets) == [TP]
    assert offsets[TP].offset == 42
    offline.broker.close.assert_called_once()


@pytest.mark.parametrize("step", ["decode", "predict", "save", "commit"])
def test_stop_on_failure(offline, step, capsys):
    actions = {
        "decode": offline.decode,
        "predict": offline.api.predict,
        "save": offline.db.save,
        "commit": offline.broker.commit,
    }
    actions[step].side_effect = RuntimeError("private")
    assert consumer.main(["--consume-test"]) == 1
    assert "private" not in capsys.readouterr().err
    offline.broker.poll.assert_called_once()
    assert offline.broker.commit.call_count == int(step == "commit")
    offline.broker.close.assert_called_once()


def test_idle(offline):
    offline.broker.poll.side_effect = [{}]
    assert consumer.main(["--consume-test"]) == 0
    offline.api.predict.assert_not_called()
    offline.broker.commit.assert_not_called()


def test_wrong_partition(offline):
    offline.broker.poll.side_effect = [{TopicPartition(consumer.TOPIC, 1): [RECORD]}]
    assert consumer.main(["--consume-test"]) == 1
    offline.decode.assert_not_called()
    offline.broker.commit.assert_not_called()


@pytest.mark.parametrize(
    "key,value",
    [
        ("DST_ENV", "production"),
        ("DST_PRODUCTION_ENABLED", "1"),
        ("DST_STREAMING_WRITE_ENABLED", "0"),
        ("DST_KAFKA_CONSUME_ENABLED", "0"),
        ("DST_KAFKA_TEST_PORT", "0"),
        ("DST_KAFKA_TEST_PORT", "９０９２"),
        ("DST_STREAMING_ARCHIVE_ID", ""),
    ],
)
def test_guards(offline, key, value):
    os.environ[key] = value
    assert consumer.main(["--consume-test"]) == 1
    offline.factory.assert_not_called()
    offline.client.assert_not_called()
    offline.store.assert_not_called()


def test_manual_configuration():
    admin = Mock()
    admin.list_topics.return_value = [consumer.TOPIC]
    with (
        patch("kafka.admin.KafkaAdminClient", return_value=admin),
        patch("kafka.KafkaConsumer") as factory,
    ):
        consumer._consumer("127.0.0.1:9092", "test")
    args = factory.call_args.kwargs
    assert args["enable_auto_commit"] is False
    assert args["allow_auto_create_topics"] is False
    assert args["auto_offset_reset"] == "earliest"
    assert args["max_poll_records"] == 1
    admin.close.assert_called_once()


def test_replay_after_commit_failure(offline, capsys):
    offline.broker.commit.side_effect = [RuntimeError("private"), None]
    offline.broker.poll.side_effect = [{TP: [RECORD]}, {TP: [RECORD]}]
    offline.db.save.side_effect = [True, False]
    args = ["--consume-test", "--limit", "1"]
    assert consumer.main(args) == 1
    error = capsys.readouterr().err
    assert "confirmation Kafka" in error and "offset=41" in error
    assert "private" not in error
    assert consumer.main(args) == 0
    assert "ajouts=0 | doublons=1" in capsys.readouterr().out
    assert offline.db.save.call_count == 2
    assert offline.broker.commit.call_count == 2
    for attempt in offline.broker.commit.call_args_list:
        assert attempt.kwargs["offsets"][TP].offset == 42


def test_unknown_storage_result_blocks_commit(offline, capsys):
    offline.db.save.return_value = None
    assert consumer.main(["--consume-test"]) == 1
    assert "stockage" in capsys.readouterr().err
    offline.broker.commit.assert_not_called()


def test_unexpected_batch_blocks_commit(offline):
    offline.broker.poll.side_effect = [{TP: [RECORD, RECORD]}]
    assert consumer.main(["--consume-test"]) == 1
    offline.decode.assert_not_called()
    offline.broker.commit.assert_not_called()


def test_missing_topic_stops_before_reading():
    admin = Mock()
    admin.list_topics.return_value = []
    with (
        patch("kafka.admin.KafkaAdminClient", return_value=admin),
        patch("kafka.KafkaConsumer") as factory,
        pytest.raises(RuntimeError, match="Topic de test absent"),
    ):
        consumer._consumer("127.0.0.1:9092", "test")
    admin.close.assert_called_once()
    factory.assert_not_called()
