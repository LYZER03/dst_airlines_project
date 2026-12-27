"""Lecture ponctuelle des vols historiques de Paris-CDG."""

from datetime import UTC, date, datetime, time

import requests

from shared.opensky_auth import OpenSkyAuth

AIRPORT = "LFPG"
FIELDS = {"arrival": "estArrivalAirport", "departure": "estDepartureAirport"}


class FlightError(RuntimeError):
    """Diagnostic sans corps HTTP ni jeton."""

    def __init__(self, message, status=None, retry_after=None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


def fetch_day(day: date, direction: str, auth: OpenSkyAuth) -> dict:
    if direction not in FIELDS or day >= datetime.now(UTC).date():
        raise ValueError("Direction ou date historique invalide")
    begin = int(datetime.combine(day, time.min, tzinfo=UTC).timestamp())
    params = {"airport": AIRPORT, "begin": begin, "end": begin + 86399}
    try:
        response = requests.get(
            f"https://opensky-network.org/api/flights/{direction}",
            params=params,
            headers=auth.headers(),
            timeout=(5, 45),
            allow_redirects=False,
        )
    except requests.RequestException:
        raise FlightError("Connexion OpenSky impossible") from None
    if response.status_code == 429:
        delay = response.headers.get("X-Rate-Limit-Retry-After-Seconds")
        wait = int(delay) if isinstance(delay, str) and delay.isdecimal() else 86400
        raise FlightError("HTTP 429 | quota OpenSky", 429, max(60, wait))
    if response.status_code == 404:
        raise FlightError("HTTP 404 | aucune donnée retournée pour cette période", 404)
    if response.status_code != 200:
        raise FlightError(f"HTTP {response.status_code}", response.status_code)
    try:
        flights = response.json()
    except ValueError:
        raise FlightError("HTTP 200 | réponse non JSON") from None
    if (
        not isinstance(flights, list)
        or not flights
        or not all(
            isinstance(f, dict)
            and isinstance(f.get("icao24"), str)
            and f["icao24"].strip()
            and (f.get("callsign") is None or isinstance(f["callsign"], str))
            for f in flights
        )
    ):
        raise FlightError("HTTP 200 | liste de vols vide ou invalide")
    return {
        "source": "opensky",
        "airport": AIRPORT,
        "direction": direction,
        "target_date_str": day.isoformat(),
        "params": params,
        "extracted_at": datetime.now(UTC).isoformat(),
        "raw_data": flights,
    }
