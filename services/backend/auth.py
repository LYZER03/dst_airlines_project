"""Authentification JWT et comptes de démonstration."""

import os
import re
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator
from slowapi import Limiter
from slowapi.util import get_remote_address

from shared.config import require_env

router = APIRouter()
SECRET_KEY = require_env("JWT_SECRET")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30

limiter = Limiter(key_func=get_remote_address)

security = HTTPBearer()

# Fausse base utilisateurs (À remplacer par une table SQL plus tard)
FAUSSE_BDD_UTILISATEURS = {
    "admin@dst.com": {"mdp": os.getenv("DST_ADMIN_PASSWORD"), "role": "admin"},
    "agent@dst.com": {"mdp": os.getenv("DST_AGENT_PASSWORD"), "role": "user"},
}


class UserLogin(BaseModel):
    email: str = Field(..., pattern=r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")
    password: str = Field(..., min_length=8)

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if not re.match(r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)", v):
            raise ValueError(
                "Le mot de passe doit contenir au moins 1 majuscule, 1 minuscule et 1 chiffre."
            )
        return v


def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    """Vérifie le token JWT pour toutes les routes protégées"""
    token = credentials.credentials
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email: str = payload.get("sub")
        role: str = payload.get("role")
        if email is None or role is None:
            raise HTTPException(status_code=401, detail="Identifiants invalides")
        return {"email": email, "role": role}
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expiré")
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Token invalide")


@router.post("/login", tags=["Authentification"])
@limiter.limit("5/minute")
async def login(request: Request, user: UserLogin):
    user_db = FAUSSE_BDD_UTILISATEURS.get(user.email)
    if not user_db or user_db["mdp"] != user.password:
        raise HTTPException(status_code=401, detail="Email ou mot de passe incorrect")

    access_token = create_access_token(data={"sub": user.email, "role": user_db["role"]})
    return {"access_token": access_token, "token_type": "bearer", "role": user_db["role"]}


# ==========================================
# 6. ROUTES PROTÉGÉES (Nécessitent un Token)
# ==========================================
# Remarque : L'ajout de `current_user: dict = Depends(get_current_user)`
# verrouille automatiquement la route !
@router.get("/users/me", tags=["Utilisateurs"])
def read_users_me(current_user: dict = Depends(get_current_user)):
    """Retourne les infos de l'utilisateur actuellement connecté."""
    return {
        "message": "Profil récupéré avec succès",
        "email": current_user["email"],
        "role": current_user["role"],
    }


@router.get("/admin/logs", tags=["Administration"])
def get_admin_logs(current_user: dict = Depends(get_current_user)):
    """Route strictement réservée aux administrateurs."""
    # On vérifie manuellement si le rôle est bien 'admin'
    if current_user["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Accès refusé. Privilèges administrateur requis.",
        )

    return {
        "message": "Accès autorisé",
        "logs_systeme": [
            "08:00 - Redémarrage serveur Kafka",
            "09:15 - Mise à jour du modèle XGBoost",
        ],
    }
