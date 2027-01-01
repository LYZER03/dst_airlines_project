"""API de prédiction pour le consommateur Kafka."""

from fastapi import FastAPI, HTTPException

from ml.v1.inference import feature_row, load_classifier, predict
from services.prediction.schemas import FlightData
from services.prediction.v2.routes import router as prediction_v2

app = FastAPI(
    title="API Prédiction Retards DST Airlines",
    description=(
        "Pour V2, collez dans **Authorize** le JWT obtenu via **POST /login** du backend. "
        "Consultez **GET /v2/model/info** avant de préparer une prédiction. "
        "La différence entre horaire prévu et décision doit correspondre à horizon_minutes. "
        "Le parcours V2 sert à la simulation rétrospective sur CDG."
    ),
)
app.include_router(prediction_v2)
model, meta = load_classifier()


def build_features(flight):
    return feature_row(flight, meta, model)


@app.get("/")
def root():
    return {
        "service": "API Prédiction Retards DST Airlines",
        "documentation": "/docs",
        "model_loaded": model is not None,
    }


@app.get("/health")
def health():
    return {"status": "ok" if model is not None else "degraded", "model_loaded": model is not None}


@app.post("/predict")
def predict_delay(flight: FlightData):
    if model is None:
        raise HTTPException(status_code=503, detail="Modèle non chargé")
    try:
        df_input = build_features(flight.model_dump())
        prediction, probabilite = predict(model, df_input)
        return {
            "callsign": flight.callsign,
            "is_delayed_prediction": bool(prediction),
            "delay_probability": float(probabilite),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
