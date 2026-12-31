from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from services.prediction.v2 import app as service


def test_prediction_startup_rejects_missing_archive(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-only" * 8)
    monkeypatch.delenv("DST_ML_V2_ARCHIVE", raising=False)
    with pytest.raises(HTTPException) as error, TestClient(service.app):
        pass
    assert error.value.status_code == 503


def test_prediction_ready_v2_only(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-only" * 8)
    loader = Mock()
    monkeypatch.setattr(service, "get_models", loader)
    with TestClient(service.app) as client:
        loader.assert_called_once_with()
        assert client.get("/health").json() == {"status": "ok"}
        assert client.get("/v2/model/info").status_code in (401, 403)
        assert client.post("/v2/predict", json={}).status_code in (401, 403)
        assert client.post("/predict", json={}).status_code == 404
