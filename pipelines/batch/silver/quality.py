"""Contrôles bloquants avant tout chargement."""

from .flights import KEY


def identity(row):
    return tuple(row[field] for field in KEY) + (row["bronze_id"],)


def validate(rows, expected):
    if len(rows) != len(expected) or {identity(row) for row in rows} != set(expected):
        raise ValueError("Écart entre les mouvements Bronze et Silver")
    keys = set()
    links = set()
    for row in rows:
        key = tuple(row[field] for field in KEY)
        if key in keys or None in key:
            raise ValueError("Clé Silver absente ou dupliquée")
        keys.add(key)
        uid = row["opensky"]["bronze_id"]
        if uid is not None:
            if uid in links:
                raise ValueError("Observation OpenSky attribuée plusieurs fois")
            links.add(uid)
        delay = row["delay_minutes"]
        if row["is_eligible"]:
            if delay is None or row["is_delayed"] != int(delay > 15):
                raise ValueError("Cible incohérente")
        elif delay is not None or row["is_delayed"] is not None:
            raise ValueError("Cible présente pour un mouvement exclu")
