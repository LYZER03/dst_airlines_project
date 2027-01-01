"""Contrôle du manifeste OpenSky commun à la synchronisation, Silver et Airflow."""


def observation_ids(manifest):
    """Retourner les identifiants uniques ou refuser un manifeste incohérent."""
    ids = manifest.get("observation_ids")
    if not isinstance(ids, list) or not ids or not all(isinstance(uid, str) and uid for uid in ids):
        raise ValueError("identites_invalides")
    unique = set(ids)
    count = manifest.get("unique_records")
    if type(count) is not int or len(unique) != len(ids) or len(ids) != count:
        raise ValueError("volume_incoherent")
    return unique
