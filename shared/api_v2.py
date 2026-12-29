"""Contrats Pydantic V2 communs aux API de données et de prédiction."""

from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

Direction = Literal["arrival", "departure"]
Airport = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Z]{3}$")]
Rate = Annotated[float, Field(ge=0, le=1)]
Count = Annotated[int, Field(ge=0, strict=True)]
Day = Annotated[date, Field(ge=date(2026, 1, 1), le=date(2026, 12, 31))]


def _utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


Instant = Annotated[AwareDatetime, AfterValidator(_utc)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class PredictionInput(Contract):
    """Horaire prévu et historique du trajet disponibles à la décision, sans cible."""

    direction: Direction
    departure_airport: Airport | None
    arrival_airport: Airport | None
    scheduled_utc: Instant
    decision_utc: Instant
    prior_route_flights: Count | None
    prior_route_avg_delay_minutes: float | None
    prior_route_delay_rate: Rate | None

    @model_validator(mode="after")
    def check_context(self):
        cdg = self.arrival_airport if self.direction == "arrival" else self.departure_airport
        if cdg != "CDG":
            raise ValueError("Le mouvement doit concerner CDG dans le sens indiqué")
        if self.decision_utc > self.scheduled_utc:
            raise ValueError("Décision postérieure à l'horaire prévu")
        if not (self.departure_airport and self.arrival_airport) and self.prior_route_flights is not None:
            raise ValueError("Historique impossible sans trajet identifié")
        stats = (self.prior_route_avg_delay_minutes, self.prior_route_delay_rate)
        if not self.prior_route_flights and any(v is not None for v in stats):
            raise ValueError("Statistiques sans historique")
        if self.prior_route_flights and any(v is None for v in stats):
            raise ValueError("Historique incomplet")
        return self

    def model_row(self) -> dict:
        """Ordre des neuf variables Gold. Lundi vaut 1, dimanche vaut 7."""
        return {
            "direction": self.direction,
            "departure_airport": self.departure_airport,
            "arrival_airport": self.arrival_airport,
            "scheduled_hour_utc": self.scheduled_utc.hour,
            "scheduled_isodow_utc": self.scheduled_utc.isoweekday(),
            "scheduled_month_utc": self.scheduled_utc.month,
            "prior_route_flights": self.prior_route_flights,
            "prior_route_avg_delay_minutes": self.prior_route_avg_delay_minutes,
            "prior_route_delay_rate": self.prior_route_delay_rate,
        }


class ModelInfo(Contract):
    classifier: str
    regressor: str
    feature_version: str
    history_mode: Literal["strict", "simulated"]
    horizon_minutes: Count


class PredictionOutput(Contract):
    is_delayed_prediction: bool
    delay_probability: Rate
    predicted_delay_minutes: float
    model: ModelInfo
