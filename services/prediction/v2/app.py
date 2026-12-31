"""Standalone V2 inference service. Fail startup if the archive cannot load."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from services.prediction.v2.models import get_models
from services.prediction.v2.routes import router


@asynccontextmanager
async def lifespan(app: FastAPI):
    from services.backend.auth import get_current_user

    if not callable(get_current_user):
        raise RuntimeError("JWT verification unavailable")
    get_models()
    yield


app = FastAPI(title="DST Airlines - Prediction V2", lifespan=lifespan)
app.include_router(router)


@app.get("/health", include_in_schema=False)
def health():
    return {"status": "ok"}
