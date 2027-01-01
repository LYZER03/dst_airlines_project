"""Variables Gold 2026 pour une simulation rétrospective à horizon explicite.

Entrée : mouvements de extract_day, toutes dates utiles réunies, sans doublons.
Sortie : bronze_id -> colonnes à charger après résolution de movement_id.
Le chargeur devra ajouter movement_id et laisser PostgreSQL générer le calendrier.
Les horaires et trajets Silver sont des valeurs finales, sans historique des
révisions. Il reste à vérifier leur disponibilité avant un usage opérationnel.
"""

from datetime import UTC, datetime, timedelta
from math import isfinite

# Liste positive pour la sélection ML après lecture de gold_ml_features_v2.
# is_delayed est exclusivement la cible. Les identifiants sont hors modèle.
MODEL_COLUMNS = (
    "direction",
    "departure_airport",
    "arrival_airport",
    "scheduled_hour_utc",
    "scheduled_isodow_utc",
    "scheduled_month_utc",
    "prior_route_flights",
    "prior_route_avg_delay_minutes",
    "prior_route_delay_rate",
)


def _utc(value):
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("Horodatage avec fuseau requis")
    return value.astimezone(UTC)


def _route(row):
    origin, destination = row["departure_airport"], row["arrival_airport"]
    if not origin or not destination:
        return None
    return row["direction"], origin, destination


def _timeline(movements, horizon, cutoff, lag):
    """Trier séparément les décisions à prendre et les résultats disponibles."""
    decisions = []
    events = []
    seen = set()
    for row in movements:
        uid = row["bronze_id"]
        if not isinstance(uid, str) or not uid or uid in seen:
            raise ValueError("Identifiant Bronze absent ou dupliqué")
        seen.add(uid)
        if not row["is_eligible"]:
            continue
        planned = _utc(row["scheduled_utc"])
        actual = _utc(row["actual_utc"])
        processed = _utc(row["silver_processed_at"])
        delay = row["delay_minutes"]
        if type(delay) not in (int, float) or not isfinite(delay):
            raise ValueError("Retard Silver invalide")
        route = _route(row)
        decisions.append((planned - horizon, uid, planned, route, row))
        observed = processed if lag is None else actual + timedelta(minutes=lag)
        available = max(planned, actual, observed)
        if route is not None and (cutoff is None or available < cutoff):
            # La borne prévue empêche aussi qu'un vol très en avance
            # contribue à sa propre prédiction, même à horizon zéro.
            events.append((available, uid, route, delay))
    decisions.sort()
    events.sort()
    return decisions, events


def build_features(movements, *, horizon_minutes, history_cutoff_utc=None, simulated_lag_minutes=None):
    """Calcul cumulatif par trajet orienté, sans horizon implicite.

    Par défaut, attendre l'événement et le traitement Silver. Pour une étude
    rétrospective, simulated_lag_minutes remplace la date de traitement par
    une hypothèse explicite de délai après l'événement, jamais par un résultat futur.
    Les compteurs décrivent seulement les journées présentes dans le lot.
    Ce calcul simule un historique évolutif. Pour le figer à une date de
    coupure, renseigner history_cutoff_utc.
    """
    if type(horizon_minutes) is not int or horizon_minutes < 0:
        raise ValueError("Horizon entier positif ou nul requis")
    horizon = timedelta(minutes=horizon_minutes)
    cutoff = _utc(history_cutoff_utc) if history_cutoff_utc is not None else None
    mode = cutoff.isoformat() if cutoff is not None else 'rolling'
    lag = simulated_lag_minutes
    if lag is not None:
        if type(lag) is not int or lag < 0:
            raise ValueError("Délai simulé invalide")
        mode += f"-simlag{lag}"

    decisions, events = _timeline(movements, horizon, cutoff, lag)
    version = f"2026.1-h{horizon_minutes}-{mode}"
    totals = {}
    result = {}
    cursor = 0
    for decision, uid, planned, route, row in decisions:
        # Un résultat disponible à l’instant de la décision est encore exclu.
        while cursor < len(events) and events[cursor][0] < decision:
            _, _, past_route, past_delay = events[cursor]
            count, total, delayed = totals.get(past_route, (0, 0.0, 0))
            totals[past_route] = count + 1, total + past_delay, delayed + int(past_delay > 15)
            cursor += 1

        count, total, delayed = totals.get(route, (0, 0.0, 0))
        result[uid] = {
            "decision_utc": decision,
            "scheduled_utc": planned,
            "direction": row["direction"],
            "departure_airport": row["departure_airport"],
            "arrival_airport": row["arrival_airport"],
            "prior_route_flights": count if route is not None else None,
            "prior_route_avg_delay_minutes": total / count if count else None,
            "prior_route_delay_rate": delayed / count if count else None,
            "is_delayed": int(row["delay_minutes"] > 15),
            "feature_version": version,
        }
    return result
