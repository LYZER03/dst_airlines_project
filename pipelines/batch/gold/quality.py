"""Contrôles bloquants sur un lot Gold complet, avant toute écriture."""

from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from math import fsum, isclose, isfinite
from operator import itemgetter

from .extract import SILVER_VERSION

KEYS = {
    "gold_daily_kpis": ("target_date", "direction"),
    "gold_route_stats": ("target_date", "direction", "departure_airport", "arrival_airport"),
    "gold_hourly_traffic": ("scheduled_hour_utc", "direction"),
}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _utc(value):
    _require(isinstance(value, datetime) and value.utcoffset() is not None, "Fuseau absent")
    return value.astimezone(UTC)


def _reference(by_day):
    counts = {}
    for iso, sides in by_day.items():
        day = date.fromisoformat(iso)
        _require(day.year == 2026 and day.isoformat() == iso, "Date P1 invalide")
        _require(set(sides) == {"arrival", "departure"}, "Directions P1 incomplètes")
        for side, n in sides.items():
            _require(type(n) is int and n > 0, "Volume P1 invalide")
            counts[day, side] = n
    _require(counts, "Bilan P1 vide")
    return counts


def _route(row):
    return row["direction"], row["departure_airport"], row["arrival_airport"]


def _check_movements(rows, expected):
    counts = Counter()
    batches = {}
    eligible = {}
    sky_ids = set()
    for row in rows:
        day, side = row["target_date"], row["direction"]
        counts[day, side] += 1
        _require(row["source"] == "airfrance_klm" and row["airport"] == "CDG", "Périmètre Gold")
        _require(row["transform_version"] == SILVER_VERSION, "Version Silver inattendue")
        stamp = _utc(row["silver_processed_at"])
        _require(batches.setdefault(day, stamp) == stamp, "Lots Silver mélangés")
        sky = row["opensky"]
        uid = sky.get("bronze_id")
        if sky["match_status"] == "unique_candidate":
            _require(
                uid and uid not in sky_ids and sky["candidate_count"] == 1
                and sky["import_status"] == "complete",
                "Candidat OpenSky incohérent ou réutilisé",
            )
            sky_ids.add(uid)
        else:
            _require(uid is None, "Identité OpenSky sans candidat unique")
        if not row["is_eligible"]:
            continue
        endpoint = "arrival_airport" if side == "arrival" else "departure_airport"
        _require(row[endpoint] == "CDG", "Segment CDG incohérent")
        delay = (_utc(row["actual_utc"]) - _utc(row["scheduled_utc"])).total_seconds() / 60
        _require(
            isclose(delay, row["delay_minutes"], rel_tol=0, abs_tol=1e-6)
            and (delay > 15) == (row["delay_minutes"] > 15),
            "Retard incompatible avec les horaires",
        )
        eligible[row["bronze_id"]] = row
    _require(counts == expected, "Écart de volumes avec le bilan P1")
    return eligible


def _history(eligible, lag):
    # Vérification indépendante du balayage chronologique de features.py.
    events = defaultdict(list)
    for uid, row in eligible.items():
        route = _route(row)
        if all(route):
            actual = _utc(row["actual_utc"])
            observed = _utc(row["silver_processed_at"]) if lag is None else actual + timedelta(minutes=lag)
            available = max(actual, _utc(row["scheduled_utc"]), observed)
            events[route].append((available, uid, row["delay_minutes"]))
    index = {}
    for route, values in events.items():
        times, sums, delayed = [], [0.0], [0]
        for stamp, _, delay in sorted(values):
            times.append(stamp)
            sums.append(sums[-1] + delay)
            delayed.append(delayed[-1] + int(delay > 15))
        index[route] = times, sums, delayed
    return index


def _check_features(eligible, features, horizon, cutoff, lag):
    _require(set(features) == set(eligible), "Population ML différente des mouvements éligibles")
    index = _history(eligible, lag)
    mode = cutoff.isoformat() if cutoff is not None else "rolling"
    if lag is not None:
        mode += f"-simlag{lag}"
    version = f"2026.1-h{horizon}-{mode}"
    for uid, row in eligible.items():
        decision = _utc(row["scheduled_utc"]) - timedelta(minutes=horizon)
        limit = min(decision, cutoff) if cutoff is not None else decision
        route = _route(row)
        count = mean = rate = None
        if all(route):
            times, sums, delayed = index[route]
            # Les résultats horodatés exactement à la limite sont exclus.
            count = bisect_left(times, limit)
            if count:
                mean = sums[count] / count
                rate = delayed[count] / count
        expected = {
            "decision_utc": decision,
            "scheduled_utc": row["scheduled_utc"],
            "direction": row["direction"],
            "departure_airport": row["departure_airport"],
            "arrival_airport": row["arrival_airport"],
            "prior_route_flights": count,
            "prior_route_avg_delay_minutes": mean,
            "prior_route_delay_rate": rate,
            "is_delayed": int(row["delay_minutes"] > 15),
            "feature_version": version,
        }
        _require(features[uid] == expected, f"Variables ML ou horizon incohérents pour {uid}")


def _independent_kpis(rows):
    """Réconciliation directe par groupes, indépendante du calcul de production."""
    daily, routes, hours = defaultdict(list), defaultdict(list), Counter()
    for row in rows:
        day, side = row["target_date"], row["direction"]
        daily[day, side].append(row)
        if row["is_eligible"]:
            origin = (row["departure_airport"] or "").strip()
            dest = (row["arrival_airport"] or "").strip()
            if origin and dest:
                routes[day, side, origin, dest].append(row)
        if row["scheduled_utc"] is not None and (
            row["is_eligible"] or row["exclusion_reason"] in {"cancelled", "diverted", "missing_times"}
        ):
            stamp = _utc(row["scheduled_utc"])
            hours[stamp.replace(minute=0, second=0, microsecond=0), side] += 1

    result = {name: [] for name in KEYS}
    for table, groups in (("gold_daily_kpis", daily), ("gold_route_stats", routes)):
        for key, group in groups.items():
            values = sorted(r["delay_minutes"] for r in group if r["is_eligible"])
            n = len(values)
            record = dict(zip(KEYS[table], key, strict=True))
            record.update(
                eligible_movements=n,
                delayed_movements=n - bisect_right(values, 15),
                avg_delay_minutes=fsum(values) / n if n else None,
            )
            if table == "gold_daily_kpis":
                record["total_movements"] = len(group)
                record["cancelled_movements"] = sum(
                    r["exclusion_reason"] == "cancelled" for r in group
                )
            else:
                record["median_delay_minutes"] = (values[(n - 1) // 2] + values[n // 2]) / 2
            result[table].append(record)
    result["gold_hourly_traffic"] = [
        dict(scheduled_hour_utc=hour, direction=side, scheduled_movements=n)
        for (hour, side), n in hours.items()
    ]
    return result


def _check_keys(rows):
    ids, keys = set(), set()
    for row in rows:
        key = row["target_date"], row["direction"], row["flight_id"]
        uid = row["bronze_id"]
        _require(uid and key[-1] and uid not in ids and key not in keys, "Doublon ou clé absente")
        ids.add(uid)
        keys.add(key)
        reason = row["exclusion_reason"]
        if row["is_eligible"] is True:
            _require(reason is None and isfinite(row["delay_minutes"]), "Cible invalide")
        else:
            _require(
                row["is_eligible"] is False and row["delay_minutes"] is None
                and reason in {"surface", "review_2c", "missing_segment", "ambiguous_segment",
                               "cancelled", "diverted", "missing_times"},
                "Exclusion invalide",
            )


def _check_kpis(expected, actual):
    _require(set(actual) == set(KEYS), "Tables KPI inattendues")
    for table, fields in KEYS.items():
        key = itemgetter(*fields)
        wanted = {key(row): row for row in expected[table]}
        received = {key(row): row for row in actual[table]}
        _require(len(received) == len(actual[table]), f"Clé dupliquée dans {table}")
        _require(received == wanted, f"Écart dans {table}")


def validate_gold(movements, features, aggregations, *, expected_by_day, horizon_minutes,
                  history_cutoff_utc=None, simulated_lag_minutes=None):
    """Lever ValueError en cas d'écart. expected_by_day vient du bilan P1 par date ISO.

    Fournir des listes réutilisables, pas des curseurs consommables par le contrôle.
    Les indicateurs de couverture sont informatifs et ne filtrent aucun mouvement.
    """
    _require(isinstance(movements, (list, tuple)), "Lot matérialisé requis")
    _require(type(horizon_minutes) is int and horizon_minutes >= 0, "Horizon invalide")
    cutoff = _utc(history_cutoff_utc) if history_cutoff_utc is not None else None
    reference = _reference(expected_by_day)
    lag = simulated_lag_minutes
    _require(lag is None or (type(lag) is int and lag >= 0), "Délai simulé invalide")
    _check_keys(movements)
    expected = _independent_kpis(movements)
    eligible = _check_movements(movements, reference)
    _check_features(eligible, features, horizon_minutes, cutoff, lag)
    _check_kpis(expected, aggregations)
    return {
        "movements": len(movements),
        "eligible": len(eligible),
        "delayed": sum(r["delay_minutes"] > 15 for r in eligible.values()),
        "with_history": sum(bool(f["prior_route_flights"]) for f in features.values()),
        "weather_status": dict(Counter(r["weather_status"] for r in movements)),
        "opensky_status": dict(Counter(r["opensky"]["match_status"] for r in movements)),
    }
