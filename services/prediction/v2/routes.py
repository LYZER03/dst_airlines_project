"""Prédiction V2 à partir des informations fournies à l'heure de décision."""

import logging
from math import isclose

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from pipelines.batch.gold.features import MODEL_COLUMNS
from services.prediction.v2.models import get_models
from shared.api_v2 import ModelInfo, PredictionInput, PredictionOutput

LOG = logging.getLogger(__name__)
bearer = HTTPBearer()


def authorize(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    """Charger la dépendance JWT seulement pour V2 afin de préserver le démarrage V1."""
    try:
        from services.backend.auth import get_current_user
    except (RuntimeError, ImportError):
        raise HTTPException(503, "Authentification V2 indisponible") from None
    return get_current_user(credentials)


router = APIRouter(
    prefix="/v2",
    tags=["Prédictions CDG 2026"],
    dependencies=[Depends(authorize)],
    responses={
        401: {"description": "Jeton absent, invalide ou expiré"},
        403: {"description": "Authentification Bearer requise"},
        503: {"description": "Authentification, modèles ou inférence indisponibles"},
    },
)


@router.get(
    "/model/info",
    response_model=ModelInfo,
    summary="Consulter les modèles actifs et leur horizon",
)
def model_info():
    """Modèles actifs et horizon attendu, sans chemin local ni données d'entraînement."""
    return get_models().info


@router.post(
    "/predict",
    response_model=PredictionOutput,
    summary="Estimer la probabilité et la durée du retard",
)
def predict_v2(flight: PredictionInput):
    """Le client fournit les statistiques de trajet connues à la décision.

    Exemple pour un horizon de **60 minutes** et un trajet sans historique.
    Adaptez decision_utc à l’horizon annoncé par le service.

    ```json
    {
      "direction": "arrival",
      "departure_airport": "FIH",
      "arrival_airport": "CDG",
      "scheduled_utc": "2026-07-01T14:00:00Z",
      "decision_utc": "2026-07-01T13:00:00Z",
      "prior_route_flights": 0,
      "prior_route_avg_delay_minutes": null,
      "prior_route_delay_rate": null
    }
    ```

    Si le trajet est inconnu, envoyez les trois champs historiques à null.
    Avec un historique positif, fournissez la moyenne signée et le taux entre 0 et 1.
    Une décision hors horizon renvoie 422.

    La classe et la durée signée viennent de deux modèles distincts.
    Une valeur négative en minutes correspond à une avance.
    """
    models = get_models()
    elapsed = (flight.scheduled_utc - flight.decision_utc).total_seconds()
    if elapsed != 60 * models.info.horizon_minutes:
        raise HTTPException(422, "Horizon différent de celui des modèles")
    try:
        row = flight.model_row()
        if tuple(row) != MODEL_COLUMNS:
            raise ValueError("Variables incompatibles")
        frame = pd.DataFrame([row], columns=MODEL_COLUMNS)
        for key in ("prior_route_flights", "prior_route_avg_delay_minutes", "prior_route_delay_rate"):
            frame[key] = frame[key].astype(float)
        labels = np.asarray(models.classifier.predict(frame))
        probabilities = np.asarray(models.classifier.predict_proba(frame), dtype=float)
        delays = np.asarray(models.regressor.predict(frame), dtype=float)
        if labels.shape != (1,) or labels[0] not in (0, 1):
            raise ValueError("Classe invalide")
        if (
            probabilities.shape != (1, 2)
            or not ((probabilities >= 0) & (probabilities <= 1)).all()
            or not isclose(float(probabilities.sum()), 1.0, abs_tol=1e-6)
        ):
            raise ValueError("Probabilités invalides")
        if delays.shape != (1,) or not np.isfinite(delays[0]):
            raise ValueError("Retard invalide")
        # get_models vérifie l'ordre des classes [0, 1].
        return PredictionOutput(
            is_delayed_prediction=bool(labels[0]),
            delay_probability=float(probabilities[0, 1]),
            predicted_delay_minutes=float(delays[0]),
            model=models.info,
        )
    except Exception as error:
        LOG.warning("Inférence V2 indisponible (%s)", type(error).__name__)
        raise HTTPException(503, "Prédiction V2 indisponible") from None
