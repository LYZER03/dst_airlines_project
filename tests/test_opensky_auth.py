from unittest.mock import Mock

import pytest
import requests

from shared import opensky_auth as auth
from scripts.diagnostics import check_opensky_auth as check


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / "credentials.json"
    path.write_text('{"clientId":"demo","clientSecret":"test-secret"}', encoding="utf-8-sig")
    post = Mock()
    monkeypatch.setattr(requests, "post", post)
    post.return_value.status_code = 200
    post.return_value.json.return_value = {"access_token": "test-token", "expires_in": 1800}
    return auth.OpenSkyAuth(path), post


def test_cache(client, monkeypatch):
    manager, post = client
    monkeypatch.setattr(auth, "monotonic", Mock(side_effect=[0, 1739, 1740, 1741]))
    assert manager.headers() == {"Authorization": "Bearer test-token"}
    manager.headers()
    post.assert_called_once_with(
        auth.TOKEN_URL,
        data={
            "client_id": "demo",
            "client_secret": "test-secret",
            "grant_type": "client_credentials",
        },
        timeout=(5, 20),
        allow_redirects=False,
    )
    manager.headers()
    assert post.call_count == 2
    manager.headers(force_refresh=True)
    assert post.call_count == 3


@pytest.mark.parametrize("status", [307, 400, 401, 403, 429, 503])
def test_http(client, status):
    manager, post = client
    post.return_value.status_code = status
    with pytest.raises(auth.OpenSkyAuthError, match=f"HTTP {status}"):
        manager.headers()
    post.return_value.json.assert_not_called()


def test_no_credentials(client, tmp_path):
    with pytest.raises(auth.OpenSkyAuthError):
        auth.OpenSkyAuth(tmp_path / "missing").headers()
    client[1].assert_not_called()


@pytest.mark.parametrize(
    "body", [{}, {"access_token": "abc", "expires_in": 0}, {"access_token": "", "expires_in": 60}]
)
def test_invalid_response(client, body):
    manager, post = client
    post.return_value.json.return_value = body
    with pytest.raises(auth.OpenSkyAuthError):
        manager.headers()


def test_diagnostic(client, monkeypatch, capsys):
    manager, post = client
    monkeypatch.setattr(check, "OpenSkyAuth", lambda: manager)
    assert check.main() == 0
    assert "test-token" not in capsys.readouterr().out
    monkeypatch.setattr(check, "OpenSkyAuth", lambda: auth.OpenSkyAuth(manager._path))
    post.side_effect = requests.Timeout("test-secret")
    assert check.main() == 1
    assert "test-secret" not in capsys.readouterr().out
