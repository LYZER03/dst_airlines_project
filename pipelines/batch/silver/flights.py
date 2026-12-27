"""Normalisation d'un mouvement AF-KLM à CDG, sans accès à la base."""

from datetime import UTC, date, datetime

KEY = ("source", "airport", "direction", "target_date_str", "flight_id")


def utc(value):
    try:
        dt = datetime.fromisoformat(value)
        return dt.astimezone(UTC) if dt.utcoffset() is not None else None
    except (ValueError, TypeError):
        return None


def classify(leg, raw, scheduled, actual):
    aircraft = leg.get("aircraft") or {}
    if (
        aircraft.get("typeCode") == "TRN"
        or "surface vehicle" in str(leg.get("serviceTypeName")).lower()
        or "surface equipment" in str(aircraft.get("typeName")).lower()
    ):
        return "surface"
    if aircraft.get("ownerAirlineCode") == "2C":
        return "review_2c"
    flags = leg.get("irregularity") or {}
    statuses = {
        leg.get("legStatusPublic"), leg.get("publishedStatus"), raw.get("flightStatusPublic")
    }
    if flags.get("cancelled") == "Y" or statuses & {"CANCELED", "CANCELLED"}:
        return "cancelled"
    if flags.get("diverted") == "Y" or "DIVERTED" in statuses:
        return "diverted"
    if not scheduled or not actual:
        return "missing_times"
    return None


def airport(leg, side):
    return ((leg.get(side) or {}).get("airport") or {}).get("code")


def normalize(doc):
    row = {key: doc[key] for key in KEY}
    day = date.fromisoformat(row["target_date_str"])
    if day.year != 2026 or day.isoformat() != row["target_date_str"]:
        raise ValueError("Date hors périmètre Silver 2026")
    if row["source"] != "airfrance_klm" or row["airport"] != "CDG":
        raise ValueError("Source hors périmètre Silver CDG")
    direction = row["direction"]
    if direction not in ("arrival", "departure") or not row["flight_id"]:
        raise ValueError("Clé de mouvement invalide")
    raw = doc.get("raw_data") or {}
    side = direction + "Information"
    options = [
        leg for leg in raw.get("flightLegs") or []
        if isinstance(leg, dict) and airport(leg, side) == "CDG"
    ]
    leg = options[0] if len(options) == 1 else {}
    times = (leg.get(side) or {}).get("times") or {}
    scheduled, actual = utc(times.get("scheduled")), utc(times.get("actual"))
    runway = "actualTouchDownTime" if direction == "arrival" else "actualTakeOffTime"
    if not options:
        reason = "missing_segment"
    elif len(options) > 1:
        reason = "ambiguous_segment"
    else:
        reason = classify(leg, raw, scheduled, actual)
    delay = None if reason else (actual - scheduled).total_seconds() / 60
    return {
        **row,
        "bronze_id": doc["_id"],
        "airline": (raw.get("airline") or {}).get("code"),
        "flight_number": raw.get("flightNumber"),
        "departure_airport": airport(leg, "departureInformation"),
        "arrival_airport": airport(leg, "arrivalInformation"),
        "aircraft_type": (leg.get("aircraft") or {}).get("typeCode"),
        "scheduled_utc": scheduled,
        "actual_utc": actual,
        "runway_utc": utc(times.get(runway)),
        "delay_minutes": delay,
        "is_delayed": int(delay > 15) if delay is not None else None,
        "is_eligible": reason is None,
        "exclusion_reason": reason,
    }
