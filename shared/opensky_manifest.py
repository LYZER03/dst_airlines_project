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
    rejected = manifest.get("quarantine", [])
    if not isinstance(rejected, list):
        raise ValueError("quarantaine_invalide")
    if rejected:
        total = count + len(rejected)
        indexes = set()
        for item in rejected:
            if not isinstance(item, dict) or item.get("missing") not in (
                ["firstSeen"], ["lastSeen"], ["firstSeen", "lastSeen"]
            ):
                raise ValueError("quarantaine_invalide")
            index = item.get("index")
            if type(index) is not int or not 0 <= index < total or index in indexes:
                raise ValueError("quarantaine_invalide")
            indexes.add(index)
        if manifest.get("records") != total:
            raise ValueError("volume_incoherent")
    return unique
