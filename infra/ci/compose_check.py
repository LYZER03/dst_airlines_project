"""Vérification en lecture seule de la configuration Compose avec des valeurs fictives."""

import os
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = {"mongodb", "postgres"}


def config(profiles=(), **variables):
    args = ["docker", "compose", "--env-file", "/dev/null", "-f", "docker-compose.yml"]
    for profile in profiles:
        args.extend(["--profile", profile])
    result = subprocess.run(
        [*args, "config", "--format", "json"],
        cwd=ROOT,
        env={
            "PATH": os.environ["PATH"],
            "HOME": str(Path.home()),
            "PG_PASSWORD": "test-only",
            **variables,
        },
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def main():
    assert set(config()["services"]) == BASE
    doc = config(["streaming"])
    services = doc["services"]
    assert set(services) == set(config(["*"])["services"]) == BASE | {"kafka"}
    for name, service in services.items():
        assert service["healthcheck"]["test"], name
        assert all(port["host_ip"] == "127.0.0.1" for port in service["ports"]), name
    assert doc["volumes"]["kafka_kraft_data"]["name"] == "dst_kafka_kraft_data"
    assert doc["volumes"]["mongodb_data"]["name"] == "dst_mongodb_data"
    assert doc["volumes"]["postgres_data"]["name"] == "dst_postgres_data"
    assert (
        config(MONGO_VOLUME_NAME="override_test")["volumes"]["mongodb_data"]["name"]
        == "override_test"
    )
    kafka = services["kafka"]["environment"]
    assert kafka["KAFKA_PROCESS_ROLES"] == "broker,controller"
    assert "KAFKA_ZOOKEEPER_CONNECT" not in kafka
    assert "INTERNAL://kafka:29092" in kafka["KAFKA_ADVERTISED_LISTENERS"]
    for name, volume, target in [
        ("kafka", "kafka_kraft_data", "/var/lib/kafka/data"),
        ("mongodb", "mongodb_data", "/data/db"),
        ("postgres", "postgres_data", "/var/lib/postgresql/data"),
    ]:
        assert any(
            m["source"] == volume and m["target"] == target for m in services[name]["volumes"]
        )
    assert "HOST://localhost:9092" in services["kafka"]["environment"]["KAFKA_ADVERTISED_LISTENERS"]


if __name__ == "__main__":
    main()
