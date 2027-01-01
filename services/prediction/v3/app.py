"""Serve the frozen December benchmark pair independently of the V2 service."""

import hashlib
import io
import json
import logging
import os
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Literal

import joblib
import numpy as np
import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import model_validator

from ml.v3.extract import FEATURES
from shared.api_v2 import Airport, Contract, Direction, Instant, Rate

# Trust the frozen selection, never an arbitrary path or hash from the mount.
SELECTION_SHA = "7b8555d0fc070c8a21d90a220e3513a6e63c226b92a3250ba09ae77a5a7c97ea"


class Flight(Contract):
    direction: Direction
    departure_airport: Airport | None
    arrival_airport: Airport | None
    scheduled_utc: Instant
    decision_utc: Instant

    @model_validator(mode="after")
    def check_flight(self):
        cdg = self.arrival_airport if self.direction == "arrival" else self.departure_airport
        if cdg != "CDG" or self.arrival_airport == self.departure_airport:
            raise ValueError("Trajet CDG incohérent")
        if self.scheduled_utc.year != 2026 or self.scheduled_utc - self.decision_utc != timedelta(
            hours=1
        ):
            raise ValueError("Horaire 2026 et décision à H−60 requis")
        return self

    def frame(self):
        t = self.scheduled_utc
        return pd.DataFrame(
            [
                [
                    self.direction,
                    self.departure_airport or "__MISSING__",
                    self.arrival_airport or "__MISSING__",
                    t.hour,
                    t.isoweekday(),
                    t.month,
                ]
            ],
            columns=FEATURES,
        )


class Info(Contract):
    classifier: str
    regressor: str
    threshold: Rate
    feature_version: str
    mode: Literal["retrospective"]
    horizon_minutes: Literal[60]
    quantile: Literal[0.5]
    delay_over_minutes: Literal[15] = 15


class Prediction(Contract):
    model: Info
    delay_probability: Rate
    is_delayed_prediction: bool
    predicted_delay_minutes: float


def verified(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"SHA256 invalide pour {path.name}")
    return data


def load(root):
    s = json.loads(verified(root / "reports/selection.json", SELECTION_SHA))
    c, r = s["classifier"], s["regressor"]
    info = Info(
        classifier=c["name"],
        regressor=r["name"],
        threshold=c["threshold"],
        feature_version=s["feature_version"],
        mode=s["mode"],
        horizon_minutes=s["horizon_minutes"],
        quantile=r["quantile"],
    )
    first = verified(root / "models/classification.joblib", c["sha256"])
    second = verified(root / "models/regression.joblib", r["sha256"])
    clf, reg = joblib.load(io.BytesIO(first)), joblib.load(io.BytesIO(second))
    if list(clf.classes_) != [0, 1] or any(
        tuple(m.feature_names_in_) != FEATURES for m in (clf, reg)
    ):
        raise ValueError("Modèles incompatibles")
    return info, clf, reg


@asynccontextmanager
async def lifespan(app):
    from services.backend.auth import get_current_user

    if not callable(get_current_user):
        raise RuntimeError("JWT indisponible")
    app.state.models = load(Path(os.environ["DST_ML_V3_ARCHIVE"]))
    yield


app = FastAPI(title="DST Airlines — Démonstration rétrospective V3", lifespan=lifespan)


def auth(credentials: HTTPAuthorizationCredentials = Depends(HTTPBearer())):
    from services.backend.auth import get_current_user

    return get_current_user(credentials)


@app.get("/health", include_in_schema=False)
def health():
    return {"status": "ok"}


@app.get("/v3/model/info", dependencies=[Depends(auth)])
def info(request: Request) -> Info:
    return request.app.state.models[0]


@app.post("/v3/predict", dependencies=[Depends(auth)])
def predict(request: Request, flight: Flight) -> Prediction:
    """Risque de retard > 15 min et écart médian signé en minutes (avance si négatif)."""
    meta, clf, reg = request.app.state.models
    try:
        x = flight.frame()
        p = np.asarray(clf.predict_proba(x), dtype=float)
        delay = np.asarray(reg.predict(x), dtype=float)
        if (
            p.shape != (1, 2)
            or not ((p >= 0) & (p <= 1)).all()
            or abs(p.sum() - 1) > 1e-6
            or delay.shape != (1,)
        ):
            raise ValueError("Sortie invalide")
        return Prediction(
            model=meta,
            delay_probability=float(p[0, 1]),
            is_delayed_prediction=bool(p[0, 1] >= meta.threshold),
            predicted_delay_minutes=float(delay[0]),
        )
    except Exception as exc:
        logging.getLogger(__name__).warning("Inférence V3 indisponible (%s)", type(exc).__name__)
        raise HTTPException(503, "Prédiction V3 indisponible") from None
