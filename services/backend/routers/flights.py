from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text

from services.backend.auth import get_current_user
from services.backend.tables import GOLD_TABLE, LIVE_TABLE
from shared.database import get_postgres_engine

router = APIRouter()


@router.get("/flights/alerts", tags=["Temps réel"])
def get_critical_alerts(current_user: dict = Depends(get_current_user)):
    """Renvoie uniquement les vols imminents avec une forte probabilité de retard (>80%)."""
    try:
        with get_postgres_engine().connect() as c:
            # On filtre directement en SQL pour soulager le réseau
            rows = [
                dict(r._mapping)
                for r in c.execute(
                    text(
                        f"SELECT callsign, arrival_hour, delay_proba "
                        f"FROM {LIVE_TABLE} "
                        f"WHERE delay_proba > 0.80 "
                        f"ORDER BY delay_proba DESC LIMIT 10"
                    )
                )
            ]
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Erreur DB: {e}")

    return {"alert_count": len(rows), "critical_flights": rows}


@router.get("/stats/overview", tags=["Statistiques"])
def stats_overview(current_user: dict = Depends(get_current_user)):
    """KPIs globaux du dataset historique."""
    try:
        with get_postgres_engine().connect() as c:
            total = c.execute(text(f"SELECT COUNT(*) FROM {GOLD_TABLE}")).scalar()
            delayed = c.execute(
                text(f"SELECT COUNT(*) FROM {GOLD_TABLE} WHERE is_delayed_15 = true")
            ).scalar()
            avg_delay = c.execute(
                text(f"SELECT AVG(delay_minutes) FROM {GOLD_TABLE} WHERE delay_minutes > 0")
            ).scalar()
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"PostgreSQL: {e}")
    rate = (delayed / total * 100) if total else 0
    return {
        "total_flights": total,
        "delayed_flights": delayed,
        "delay_rate_pct": round(rate, 1),
        "avg_delay_min": round(float(avg_delay), 1) if avg_delay else 0,
    }


@router.get("/flights/historical", tags=["Vols"])
def flights_historical(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    origin: Optional[str] = Query(None),
    current_user: dict = Depends(get_current_user),  # <- Route protégée !
):
    where, params = "", {"limit": limit, "offset": offset}
    if origin:
        where = "WHERE origin_airport = :origin"
        params["origin"] = origin
    try:
        with get_postgres_engine().connect() as c:
            rows = [
                dict(r._mapping)
                for r in c.execute(
                    text(
                        f"SELECT callsign, origin_airport, arrival_hour, "
                        f"delay_minutes, is_delayed_15, route_delay_rate_30d "
                        f"FROM {GOLD_TABLE} {where} LIMIT :limit OFFSET :offset"
                    ),
                    params,
                )
            ]
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"PostgreSQL: {e}")
    return {"limit": limit, "offset": offset, "count": len(rows), "data": rows}
