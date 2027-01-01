"""Contrat Swagger des deux services V2, sans chargement de modèle ni connexion."""

from fastapi import FastAPI


def test_v2_openapi(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "offline-only" * 4)
    from services.backend.v2 import flights, stats, weather
    from services.prediction.v2 import routes

    backend = FastAPI()
    for router in (flights.router, stats.router, weather.router):
        backend.include_router(router)
    prediction = FastAPI()
    prediction.include_router(routes.router)
    for service, count in ((backend, 7), (prediction, 2)):
        spec = service.openapi()
        paths = spec["paths"]
        assert len(paths) == count
        for path, methods in paths.items():
            operation = methods["post" if path == "/v2/predict" else "get"]
            assert operation["summary"]
            assert {"200", "401", "403", "503"} <= set(operation["responses"])
            for requirement in operation["security"]:
                for name in requirement:
                    assert spec["components"]["securitySchemes"][name]["scheme"] == "bearer"
            assert any(operation["security"])
    paths = backend.openapi()["paths"]
    assert "404" in paths["/v2/flights/{movement_id}"]["get"]["responses"]
    params = {p["name"]: p for p in paths["/v2/weather"]["get"]["parameters"]}
    assert params["day"]["required"]
    assert not params["hour"]["required"]
    predict = prediction.openapi()["paths"]["/v2/predict"]["post"]
    assert "422" in predict["responses"]
    assert predict["requestBody"]["required"]
