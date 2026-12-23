"""Vérification en lecture seule de la configuration Compose avec des valeurs fictives."""

import os
import itertools
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = {"mongodb", "postgres"}
PROFILES = {
    "streaming": {"kafka", "zookeeper"},
    "admin": {"mongo-express"},
    "notebook": {"jupyter"},
}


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
    for count in range(len(PROFILES) + 1):
        for selected in itertools.combinations(PROFILES, count):
            doc = config(selected)
            expected = BASE.union(*(PROFILES[p] for p in selected))
            assert set(doc["services"]) == expected, selected
            for name, service in doc["services"].items():
                assert service.get("healthcheck", {}).get("test"), name
                assert all(port["host_ip"] == "127.0.0.1" for port in service.get("ports", [])), (
                    name
                )
            print(selected, sorted(expected))
    assert doc["volumes"]["mongodb_data"]["name"] == "dst_mongodb_data"
    assert doc["volumes"]["postgres_data"]["name"] == "dst_postgres_data"
    assert (
        config(MONGO_VOLUME_NAME="override_test")["volumes"]["mongodb_data"]["name"]
        == "override_test"
    )
    services = doc["services"]
    for name, parent in [
        ("mongo-express", "mongodb"),
        ("kafka", "zookeeper"),
        ("jupyter", "postgres"),
    ]:
        assert services[name]["depends_on"][parent]["condition"] == "service_healthy"
    for name, volume, target in [
        ("mongodb", "mongodb_data", "/data/db"),
        ("postgres", "postgres_data", "/var/lib/postgresql/data"),
    ]:
        assert any(
            m["source"] == volume and m["target"] == target for m in services[name]["volumes"]
        )
    assert services["jupyter"]["environment"]["KAFKA_SERVERS"] == "kafka:29092"
    assert "HOST://localhost:9092" in services["kafka"]["environment"]["KAFKA_ADVERTISED_LISTENERS"]


if __name__ == "__main__":
    main()
