"""Client synchrone FastAPI V2 pour un consommateur de test local."""

import os
import re

import requests

from shared.api_v2 import ModelInfo, PredictionOutput
from shared.replay_policy import history_allowed

from .contracts import ReplayEvent


class PredictionError(RuntimeError):
    """Erreur sans corps HTTP, identifiants ni contenu du mouvement."""

    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def _url(name):
    value = os.getenv(name, "")
    if not value.isascii() or not value.isdecimal() or len(value) > 5 or not 1 <= int(value) <= 65535:
        raise PredictionError(f"Port de test invalide : {name}")
    return f"http://127.0.0.1:{int(value)}"


def _validate(schema, data):
    try:
        return schema.model_validate(data, strict=True)
    except ValueError:
        raise PredictionError("Réponse V2 incompatible") from None


class PredictionClient:
    """Une session par consommateur. Connexion différée au premier appel."""

    def __init__(self):
        if os.getenv("DST_ENV") != "test" or os.getenv("DST_PRODUCTION_ENABLED", "0") != "0":
            raise PredictionError("Environnement de test requis")
        self._backend = _url("DST_BACKEND_TEST_PORT")
        self._prediction = _url("DST_PREDICTION_TEST_PORT")
        self._token = None
        self._model = None
        self._session = requests.Session()
        self._session.trust_env = False
        self._closed = False

    def close(self):
        self._closed = True
        self._token = None
        self._model = None
        self._session.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _send(self, method, url, body=None, token=None):
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        try:
            response = self._session.request(
                method,
                url,
                json=body,
                headers=headers,
                timeout=(3, 30),
                allow_redirects=False,
            )
        except requests.RequestException:
            raise PredictionError("Service V2 inaccessible") from None
        finally:
            self._session.cookies.clear()
        with response:
            if response.status_code != 200:
                status = response.status_code
                raise PredictionError(f"Service V2 : HTTP {status}", status)
            try:
                return response.json()
            except ValueError:
                raise PredictionError("JSON V2 invalide") from None

    def _login(self):
        email = os.getenv("DST_STREAMING_TEST_EMAIL")
        password = os.getenv("DST_STREAMING_TEST_PASSWORD")
        if not email or not password:
            raise PredictionError("Compte de test absent")
        result = self._send("POST", self._backend + "/login", {"email": email, "password": password})
        token = result.get("access_token") if isinstance(result, dict) else None
        if (
            not isinstance(token, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", token)
            or result.get("token_type") != "bearer"
        ):
            raise PredictionError("Réponse de connexion invalide")
        self._token = token

    def _authorized(self, method, path, body=None):
        if self._closed:
            raise PredictionError("Session fermée")
        for attempt in range(2):
            if not self._token:
                self._login()
            try:
                return self._send(method, self._prediction + path, body, self._token)
            except PredictionError as error:
                if error.status != 401:
                    raise
                self._token = None
                if attempt:
                    raise

    def model_info(self) -> ModelInfo:
        if self._model is None:
            info = _validate(ModelInfo, self._authorized("GET", "/v2/model/info"))
        else:
            info = self._model
        if (
            not history_allowed(info.feature_version, info.horizon_minutes, info.history_mode)
            or not info.classifier
            or not info.regressor
        ):
            raise PredictionError("Modèle de rejeu incompatible")
        self._model = info
        return info.model_copy()

    def predict(self, event: ReplayEvent) -> PredictionOutput:
        info = self.model_info()
        try:
            body = event.prediction_body(info)
        except ValueError:
            raise PredictionError("Horizon ou version Gold incompatible") from None
        result = _validate(PredictionOutput, self._authorized("POST", "/v2/predict", body))
        if result.model != info:
            raise PredictionError("Modèle modifié pendant le rejeu")
        return result
