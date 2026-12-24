"""Client OAuth2 OpenSky pour les extractions locales. Jeton en mémoire uniquement."""

import json
from pathlib import Path
from time import monotonic

import requests

TOKEN_URL = (
    "https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token"
)


class OpenSkyAuthError(RuntimeError):
    """Erreur affichable sans contenu de requête ou de réponse."""


class OpenSkyAuth:
    def __init__(self, path: Path | None = None):
        self._path = path or Path.home() / ".opensky" / "credentials.json"
        self._token = ""
        self._refresh_at = 0.0

    def _credentials(self):
        try:
            data = json.loads(self._path.read_text(encoding="utf-8-sig"))
            client, secret = data["clientId"], data["clientSecret"]
            if not all(isinstance(s, str) and s.strip() for s in (client, secret)):
                raise ValueError
        except (OSError, KeyError, TypeError, ValueError):
            raise OpenSkyAuthError("Vérifier credentials.json, clientId et clientSecret.") from None
        return {"grant_type": "client_credentials", "client_id": client, "client_secret": secret}

    def headers(self, *, force_refresh: bool = False) -> dict[str, str]:
        now = monotonic()
        if force_refresh or now >= self._refresh_at or not self._token:
            self._token = ""
            try:
                response = requests.post(
                    TOKEN_URL, data=self._credentials(), timeout=(5, 20), allow_redirects=False
                )
            except requests.RequestException:
                raise OpenSkyAuthError("Connexion au serveur OAuth2 impossible.") from None
            if response.status_code != 200:
                raise OpenSkyAuthError(f"OpenSky OAuth2 HTTP {response.status_code}")
            try:
                data = response.json()
                token, ttl = data["access_token"], data["expires_in"]
                if not isinstance(token, str) or not token or any(c.isspace() for c in token):
                    raise ValueError
                if type(ttl) is not int or ttl <= 0:
                    raise ValueError
                if data.get("token_type", "Bearer").lower() != "bearer":
                    raise ValueError
            except (TypeError, ValueError, KeyError, AttributeError):
                raise OpenSkyAuthError("Réponse OAuth2 invalide.") from None
            self._refresh_at = now + ttl - min(60, ttl / 10)
            self._token = token
        return {"Authorization": f"Bearer {self._token}"}
