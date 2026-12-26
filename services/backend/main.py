"""Assemblage du backend et contrôle de disponibilité."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text

from services.backend import auth
from services.backend.routers import flights, predictions, weather
from shared.database import get_mongo_client, get_postgres_engine

app = FastAPI(
    title="DST Airlines - Backend API Sécurisée",
    description="API de données sécurisée : vols historiques, prédictions temps réel.",
    version="1.1.0",
)

# Ajout du Limiter et du Middleware CORS
app.state.limiter = auth.limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/", tags=["Général"])
def root():
    return {"service": "DST Airlines Backend API", "version": "1.1.0", "status": "secured"}


@app.get("/health", tags=["Général"])
def health():
    pg_ok, mongo_ok = True, True
    try:
        with get_postgres_engine().connect() as c:
            c.execute(text("SELECT 1"))
    except Exception:
        pg_ok = False
    try:
        get_mongo_client().admin.command("ping")
    except Exception:
        mongo_ok = False
    return {
        "status": "ok" if (pg_ok and mongo_ok) else "degraded",
        "postgres": pg_ok,
        "mongodb": mongo_ok,
    }


for router in (auth.router, flights.router, predictions.router, weather.router):
    app.include_router(router)
