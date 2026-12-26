from typing import Optional

from pydantic import BaseModel, Field


class FlightData(BaseModel):
    hourly_flight_count: float = Field(..., description="Trafic horaire à CDG")
    visibility_m: float = Field(..., description="Visibilité en mètres")
    route_delay_rate_30d: float = Field(..., description="Taux de retard historique de la route")
    aircraft_delay_rate_7d: float = Field(..., description="Taux de retard historique de l'avion")
    wind_gusts_kmh: float = Field(..., description="Rafales de vent (km/h)")
    arrival_hour: int = Field(..., ge=0, le=23, description="Heure d'arrivée prévue")
    day_of_week: Optional[int] = Field(0, ge=0, le=6, description="0 = lundi")
    month: Optional[int] = Field(6, ge=1, le=12)
    callsign: Optional[str] = Field(None, description="Identifiant du vol (pour traçage)")

    model_config = {
        "json_schema_extra": {
            "example": {
                "hourly_flight_count": 55,
                "visibility_m": 400,
                "route_delay_rate_30d": 0.35,
                "aircraft_delay_rate_7d": 0.30,
                "wind_gusts_kmh": 80,
                "arrival_hour": 8,
                "day_of_week": 0,
                "month": 1,
                "callsign": "AF1234",
            }
        }
    }
