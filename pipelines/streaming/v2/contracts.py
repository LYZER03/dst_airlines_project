"""Contrat du rejeu Gold. Aucun client Kafka, PostgreSQL ou HTTP à l'import."""

import hashlib
import json
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from shared.api_v2 import Contract, Day, ModelInfo, PredictionInput
from shared.replay_policy import SIMULATED_VERSION, history_allowed, simulation_enabled

TOPIC = "dst.cdg.prediction.requests.v2"
MAX_BYTES = 16_384


class ReplayInput(PredictionInput):
    """Les deux instants sont explicites, jamais des timestamps numériques."""

    @field_validator("scheduled_utc", "decision_utc", mode="before")
    @classmethod
    def check_time(cls, value):
        if isinstance(value, datetime):
            return value
        if not isinstance(value, str) or "T" not in value:
            raise ValueError("Instant ISO avec fuseau attendu")
        return value

    @field_validator("prior_route_delay_rate", "prior_route_avg_delay_minutes", mode="before")
    @classmethod
    def check_number(cls, value):
        if isinstance(value, (bool, str)):
            raise ValueError("Mesure numérique attendue")
        return value

    @model_validator(mode="after")
    def check_route(self):
        if self.departure_airport and self.arrival_airport and self.prior_route_flights is None:
            raise ValueError("Nombre de vols antérieurs requis pour un trajet identifié")
        return self


class ReplayEvent(Contract):
    schema_version: Literal["2.0"]
    event_type: Literal["cdg.historical.prediction"]
    movement_id: int = Field(strict=True, gt=0, le=2**63 - 1)
    target_date: Day
    feature_version: str = Field(max_length=96)
    payload: ReplayInput

    @property
    def horizon_minutes(self) -> int:
        delta = self.payload.scheduled_utc - self.payload.decision_utc
        if delta.microseconds or delta.seconds % 60:
            raise ValueError("Horizon entier en minutes requis")
        return delta.days * 1440 + delta.seconds // 60

    @model_validator(mode="after")
    def check_version(self):
        prefix = f"2026.1-h{self.horizon_minutes}-"
        if not self.feature_version.startswith(prefix):
            raise ValueError("Version Gold ou horizon incompatible")
        mode = self.feature_version[len(prefix):]
        if self.feature_version == SIMULATED_VERSION:
            if not simulation_enabled():
                raise ValueError("Rejeu simulé non autorisé")
        elif mode != "rolling":
            cutoff = datetime.fromisoformat(mode)
            if cutoff.utcoffset() is None or cutoff.isoformat() != mode:
                raise ValueError("Coupure Gold invalide")
        return self

    def prediction_body(self, model: ModelInfo) -> dict:
        if (
            not history_allowed(self.feature_version, self.horizon_minutes, model.history_mode)
            or model.feature_version != self.feature_version
            or model.horizon_minutes != self.horizon_minutes
        ):
            raise ValueError("Modèle incompatible avec les données Gold")
        return self.payload.model_dump(mode="json")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Clé JSON dupliquée")
        result[key] = value
    return result


def encode(event: ReplayEvent) -> tuple[bytes, bytes]:
    """Clé déterministe et valeur UTF-8 pour Kafka."""
    checked = ReplayEvent.model_validate(event.model_dump(mode="python"))
    raw = json.dumps(
        checked.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    if len(raw) > MAX_BYTES:
        raise ValueError("Événement trop volumineux")
    return hashlib.sha256(raw).hexdigest().encode("ascii"), raw


def decode(key: bytes, raw: bytes) -> ReplayEvent:
    if not isinstance(key, bytes) or not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ValueError("Message Kafka invalide")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        if not isinstance(data, dict) or not isinstance(data.get("target_date"), str):
            raise ValueError("Date AF-KLM attendue")
        event = ReplayEvent.model_validate(data)
        if event.target_date.isoformat() != data["target_date"]:
            raise ValueError("Format de date invalide")
        expected, _ = encode(event)
    except (ValueError, RecursionError, OverflowError):
        raise ValueError("Événement de rejeu invalide") from None
    if key != expected:
        raise ValueError("Clé Kafka incohérente")
    return event
