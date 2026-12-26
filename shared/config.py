"""Configuration commune aux processus Python exécutés depuis le dépôt."""
import os
from pathlib import Path
from urllib.parse import quote

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")

ML_DIR = ROOT / "ml"
MODEL_DIR = ML_DIR / "models"
CLASSIFIER_PATH = MODEL_DIR / "xgb_classifier.pkl"
META_PATH = MODEL_DIR / "model_meta.json"
METRICS_PATH = ML_DIR / "model_metrics.json"
MLFLOW_URI = "sqlite:///" + (ROOT / "mlflow.db").as_posix()

PG_HOST = os.getenv("PG_HOST", "localhost")
PG_PORT = os.getenv("PG_PORT", "5432")
PG_DB = os.getenv("PG_DB", "dst_db")
PG_USER = quote(os.getenv("PG_USER", "dst_admin"), safe="")
PG_PASSWORD = quote(os.getenv("PG_PASSWORD", ""), safe="")
POSTGRES_URI = os.getenv("POSTGRES_URI") or (
    f"postgresql://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{PG_DB}"
)
if POSTGRES_URI.startswith("postgresql://"):
    POSTGRES_URI = POSTGRES_URI.replace("postgresql://", "postgresql+psycopg2://", 1)

MONGO_DB = os.getenv("MONGO_DB", "dst_airlines")
MONGO_HOST = os.getenv("MONGO_HOST", "localhost")
MONGO_PORT = os.getenv("MONGO_PORT", "27017")
MONGO_URI = os.getenv("MONGO_URI") or f"mongodb://{MONGO_HOST}:{MONGO_PORT}"
KAFKA_SERVERS = os.getenv("KAFKA_SERVERS", "localhost:9092").split(",")
PREDICTION_URL = os.getenv("PREDICTION_URL", "http://localhost:8000/predict")

# ==========================================
# API CONFIGURATION
# ==========================================

OPENSKY_CLIENT_ID = os.getenv("OPENSKY_CLIENT_ID")
OPENSKY_CLIENT_SECRET = os.getenv("OPENSKY_CLIENT_SECRET")

AFKLM_REQUEST_INTERVAL = max(2.0, float(os.getenv("AFKLM_REQUEST_INTERVAL", "2")))

OPENSKY_REQUEST_INTERVAL = float(
    os.getenv("OPENSKY_REQUEST_INTERVAL", "3")
)

OPENMETEO_REQUEST_INTERVAL = float(
    os.getenv("OPENMETEO_REQUEST_INTERVAL", "1")
)

# ==========================================
# AIR FRANCE - KLM
# ==========================================

KLM_API_KEY = os.getenv("KLMAIRFRANCE_API_KEY")

AFKLM_BASE_URL = (
    "https://api.airfranceklm.com/opendata/flightstatus"
)

# ==========================================
# API QUOTA MANAGEMENT
# ==========================================

AFKLM_DAILY_LIMIT = int(
    os.getenv("AFKLM_DAILY_LIMIT", "100")
)

AFKLM_DAILY_BUDGET = int(
    os.getenv("AFKLM_DAILY_BUDGET", "88")
)

# Le script Cron conserve sa limite de 8 jours. La CLI manuelle accepte 10 jours.
AFKLM_BACKFILL_DAYS = min(10, int(os.getenv("AFKLM_BACKFILL_DAYS", "10")))
AFKLM_BACKFILL_BUDGET = min(80, AFKLM_DAILY_BUDGET)
AFKLM_ESTIMATED_CALLS_PER_DIRECTION = 4

# ==========================================
# API
# ==========================================

API_TIMEOUT = int(os.getenv("API_TIMEOUT", "30"))
API_MAX_RETRIES = int(os.getenv("API_MAX_RETRIES", "3"))

# ==========================================
# BUSINESS PARAMETERS
# ==========================================

AIRPORT_IATA = os.getenv("AIRPORT_IATA", "CDG")
AIRPORT_ICAO = os.getenv("AIRPORT_ICAO", "LFPG")

AIRLINE_IATA = os.getenv("AIRLINE_IATA", "AF")
AIRLINE_ICAO = os.getenv("AIRLINE_ICAO", "AFR")



def require_env(name: str) -> str:
    """Lire un paramètre obligatoire après chargement du .env du dépôt."""
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Définir {name} dans le fichier .env ou dans l’environnement")
    return value
