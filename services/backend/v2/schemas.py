"""Réponses publiques V2. Les taux sont des fractions et les heures sont en UTC."""

from math import isclose

from typing import Literal

from pydantic import Field, PositiveInt, model_validator

from shared.api_v2 import Airport, Contract, Count, Day, Direction, Instant, Rate


class Page(Contract):
    limit: int = Field(ge=1, le=500)
    offset: Count
    total: Count


class Movement(Contract):
    movement_id: PositiveInt
    target_date: Day
    direction: Direction
    flight_id: str
    airline: str | None
    flight_number: str | None
    departure_airport: str | None
    arrival_airport: str | None
    aircraft_type: str | None
    scheduled_utc: Instant | None
    actual_utc: Instant | None
    delay_minutes: float | None
    is_delayed: bool | None
    is_eligible: bool
    exclusion_reason: str | None

    @model_validator(mode="after")
    def check_delay(self):
        if not self.is_eligible:
            if not self.exclusion_reason or self.delay_minutes is not None or self.is_delayed is not None:
                raise ValueError("Mouvement exclu avec cible ou sans motif")
            return self
        cdg = self.arrival_airport if self.direction == "arrival" else self.departure_airport
        if cdg != "CDG" or self.exclusion_reason is not None:
            raise ValueError("Segment éligible incohérent")
        if self.scheduled_utc is None or self.actual_utc is None or self.delay_minutes is None:
            raise ValueError("Mouvement éligible incomplet")
        delay = (self.actual_utc - self.scheduled_utc).total_seconds() / 60
        if not isclose(delay, self.delay_minutes, abs_tol=1e-6, rel_tol=0) or self.is_delayed != (delay > 15):
            raise ValueError("Retard incohérent")
        return self


class FlightPage(Page):
    data: list[Movement]

    @model_validator(mode="after")
    def check_size(self):
        if len(self.data) > min(self.limit, max(0, self.total - self.offset)):
            raise ValueError("Taille de page incohérente")
        return self


class Weather(Contract):
    temperature_2m: float | None
    precipitation: float | None
    wind_speed_10m: float | None
    wind_gusts_10m: float | None
    weather_code: int | None
    snowfall: float | None
    cloud_cover: float | None
    cloud_cover_low: float | None
    relative_humidity_2m: float | None
    visibility: float | None


class WeatherObservation(Contract):
    scheduled_hour_utc: Instant | None
    weather_status: Literal["complete", "partial", "missing", "no_schedule"]
    weather_missing: list[str]
    weather: Weather


class MovementDetail(Movement):
    runway_utc: Instant | None
    weather_observation: WeatherObservation
    opensky_match_status: str
    opensky_import_status: str
    callsign: str | None
    icao24: str | None


class DelayStats(Contract):
    eligible_movements: Count
    delayed_movements: Count
    delay_rate: Rate | None
    avg_delay_minutes: float | None

    @model_validator(mode="after")
    def check_rate(self):
        n = self.eligible_movements
        if self.delayed_movements > n:
            raise ValueError("Trop de mouvements retardés")
        if not n:
            if self.delay_rate is not None or self.avg_delay_minutes is not None:
                raise ValueError("Taux et moyenne indéfinis sans cible")
        elif self.avg_delay_minutes is None or self.delay_rate is None or not isclose(
            self.delay_rate, self.delayed_movements / n, abs_tol=1e-7, rel_tol=0
        ):
            raise ValueError("Taux ou moyenne incohérents")
        return self


class Overview(DelayStats):
    total_movements: Count
    cancelled_movements: Count

    @model_validator(mode="after")
    def check_volume(self):
        if self.eligible_movements + self.cancelled_movements > self.total_movements:
            raise ValueError("Volumes incompatibles")
        return self


class DailyStats(Overview):
    target_date: Day
    direction: Direction


class RouteStats(DelayStats):
    target_date: Day
    direction: Direction
    departure_airport: Airport
    arrival_airport: Airport
    median_delay_minutes: float

    @model_validator(mode="after")
    def check_route(self):
        cdg = self.arrival_airport if self.direction == "arrival" else self.departure_airport
        if not self.eligible_movements or cdg != "CDG":
            raise ValueError("Trajet incohérent")
        return self


class HourlyTraffic(Contract):
    scheduled_hour_utc: Instant
    direction: Direction
    scheduled_movements: Count

    @model_validator(mode="after")
    def check_hour(self):
        hour = self.scheduled_hour_utc
        if hour.minute or hour.second or hour.microsecond:
            raise ValueError("Heure pleine UTC attendue")
        return self
