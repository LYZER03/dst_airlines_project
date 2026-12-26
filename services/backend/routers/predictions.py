from fastapi import APIRouter, Depends, Query
from sqlalchemy import text

from services.backend.auth import get_current_user
from services.backend.tables import LIVE_TABLE
from shared.database import get_postgres_engine

router = APIRouter()


@router.get("/predictions/live", tags=["Temps réel"])
def predictions_live(
    limit: int = Query(50, ge=1, le=200), current_user: dict = Depends(get_current_user)
):
    try:
        with get_postgres_engine().connect() as c:
            rows = [
                dict(r._mapping)
                for r in c.execute(
                    text(
                        f"SELECT callsign, received_at, arrival_hour, visibility_m, "
                        f"wind_gusts_kmh, is_delayed, delay_proba "
                        f"FROM {LIVE_TABLE} ORDER BY received_at DESC LIMIT :limit"
                    ),
                    {"limit": limit},
                )
            ]
    except Exception:
        return {"count": 0, "data": []}

    for r in rows:
        val = r.get("received_at")
        if val is not None and hasattr(val, "isoformat"):
            r["received_at"] = val.isoformat()
    return {"count": len(rows), "data": rows}


@router.get("/predictions/stats", tags=["Temps réel"])
def predictions_stats(current_user: dict = Depends(get_current_user)):
    try:
        with get_postgres_engine().connect() as c:
            total = c.execute(text(f"SELECT COUNT(*) FROM {LIVE_TABLE}")).scalar()
            delayed = c.execute(
                text(f"SELECT COUNT(*) FROM {LIVE_TABLE} WHERE is_delayed = true")
            ).scalar()
    except Exception:
        return {"total": 0, "delayed": 0, "delay_rate_pct": 0}
    rate = (delayed / total * 100) if total else 0
    return {"total": total, "delayed": delayed, "delay_rate_pct": round(rate, 1)}
