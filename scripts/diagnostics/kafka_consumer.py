from shared.config import KAFKA_SERVERS
from kafka import KafkaConsumer
import json


def main():
    # Création du Consumer
    consumer = KafkaConsumer(
        'live_flights_topic',
        bootstrap_servers=KAFKA_SERVERS,
        value_deserializer=lambda m: json.loads(m.decode('utf-8')),
        auto_offset_reset='earliest' # Lit les messages depuis le début
    )

    print("En écoute des nouveaux vols...")

    for message in consumer:
        print(f" Vol reçu via Kafka : {message.value}")


if __name__ == "__main__":
    main()
