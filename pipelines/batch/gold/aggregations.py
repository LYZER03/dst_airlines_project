"""Indicateurs descriptifs Gold, sans connexion ni écriture.

Passer ensemble toutes les journées du périmètre à recalculer. Une heure UTC
peut recevoir des vols de plusieurs dates AF-KLM. Ne pas additionner des taux
ni remplacer une heure complète par une heure issue d'un lot partiel.
"""

from collections import Counter, defaultdict
from datetime import UTC, datetime
from math import isfinite
from statistics import fmean, median

NON_FLIGHTS = {"surface", "review_2c", "missing_segment", "ambiguous_segment"}
EXCLUSIONS = NON_FLIGHTS | {"cancelled", "diverted", "missing_times"}


def _stats(delays):
    # delay_rate est généré par PostgreSQL, y compris NULL sans cible.
    return {
        "eligible_movements": len(delays),
        "delayed_movements": sum(value > 15 for value in delays),
        "avg_delay_minutes": fmean(delays) if delays else None,
    }


def _hour(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Heure prévue avec fuseau requise")
    return value.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def build_aggregations(movements):
    """Produire les colonnes insérables des trois tables à partir de extract_day."""
    totals = Counter()
    cancelled = Counter()
    daily_delays = defaultdict(list)
    route_delays = defaultdict(list)
    scheduled_by_hour = Counter()
    ids = set()
    keys = set()

    for row in movements:
        day, side = row["target_date"], row["direction"]
        pair = day, side
        key = day, side, row["flight_id"]
        uid = row["bronze_id"]
        if key in keys or uid in ids:
            raise ValueError("Mouvement dupliqué")
        keys.add(key)
        ids.add(uid)
        if side not in ("arrival", "departure"):
            raise ValueError("Direction inconnue")
        reason = row["exclusion_reason"]
        delay = row["delay_minutes"]
        planned = row["scheduled_utc"]
        totals[pair] += 1
        if row["is_eligible"] is True:
            if (
                reason is not None
                or planned is None
                or type(delay) not in (int, float)
                or not isfinite(delay)
            ):
                raise ValueError("Mouvement éligible incohérent")
            daily_delays[pair].append(delay)
            origin = (row["departure_airport"] or "").strip()
            destination = (row["arrival_airport"] or "").strip()
            if origin and destination:
                route_delays[day, side, origin, destination].append(delay)
        elif row["is_eligible"] is False and reason in EXCLUSIONS and delay is None:
            cancelled[pair] += int(reason == "cancelled")
        else:
            raise ValueError("Exclusion Silver incohérente")

        # Le trafic prévu inclut les vols annulés, même sans cible ML.
        if planned is not None and reason not in NON_FLIGHTS:
            scheduled_by_hour[_hour(planned), side] += 1

    return {
        "gold_daily_kpis": [
            {
                "target_date": day,
                "direction": side,
                "total_movements": count,
                "cancelled_movements": cancelled[day, side],
                **_stats(daily_delays[day, side]),
            }
            for (day, side), count in sorted(totals.items())
        ],
        "gold_route_stats": [
            {
                "target_date": day,
                "direction": side,
                "departure_airport": origin,
                "arrival_airport": destination,
                "median_delay_minutes": median(values),
                **_stats(values),
            }
            for (day, side, origin, destination), values in sorted(route_delays.items())
        ],
        "gold_hourly_traffic": [
            {"scheduled_hour_utc": hour, "direction": side, "scheduled_movements": count}
            for (hour, side), count in sorted(scheduled_by_hour.items())
        ],
    }
