from fastapi import APIRouter, Depends, HTTPException

from services.backend.auth import get_current_user
from shared.database import get_mongo_db

router = APIRouter()


@router.get("/weather/latest", tags=["Météo"])
def weather_latest(current_user: dict = Depends(get_current_user)):
    try:
        db = get_mongo_db()
        col = next(
            (
                c
                for c in db.list_collection_names()
                if "weather" in c.lower() or "meteo" in c.lower()
            ),
            None,
        )
        if not col:
            return {"warning": "Aucune collection météo", "data": None}
        doc = db[col].find_one({}, {"_id": 0}, sort=[("_id", -1)])
        return {"collection": col, "data": doc}
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"MongoDB: {e}")
