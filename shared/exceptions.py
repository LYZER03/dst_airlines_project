"""Exceptions métier du projet DST Airlines."""


class NoDataError(Exception):
    """Aucune donnée disponible pour la requête."""

    pass


class OutOfRangeError(Exception):
    """Date demandée hors de la période accessible."""

    pass