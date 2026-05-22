"""
Capa de seguridad: hashing de passwords (argon2) y emision/verificacion de JWT.
"""

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional, Dict, Any

from jose import jwt, JWTError
from passlib.context import CryptContext

from src.infrastructure.database import settings


# ============================================================
# Password hashing (argon2)
# ============================================================
_pwd_context = CryptContext(schemes=["argon2"], deprecated="auto")


def hash_password(plain: str) -> str:
    if len(plain) < settings.PASSWORD_MIN_LENGTH:
        raise ValueError(f"Password debe tener al menos {settings.PASSWORD_MIN_LENGTH} caracteres")
    return _pwd_context.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return _pwd_context.verify(plain, hashed)
    except Exception:
        return False


# ============================================================
# JWT
# ============================================================
TOKEN_TYPE_ACCESS = "access"
TOKEN_TYPE_REFRESH = "refresh"


def _now() -> datetime:
    return datetime.utcnow()


def create_access_token(user_id: int, email: str, role: str, permissions: list[str]) -> tuple[str, int]:
    """Devuelve (token, expires_in_seconds)."""
    expire = _now() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload: Dict[str, Any] = {
        "sub": str(user_id),
        "email": email,
        "role": role,
        "perms": permissions,
        "type": TOKEN_TYPE_ACCESS,
        "iat": int(_now().timestamp()),
        "exp": int(expire.timestamp()),
    }
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return token, settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60


def create_refresh_token(user_id: int) -> tuple[str, datetime, str]:
    """
    Genera refresh token opaco (random) + jwt envoltorio para portabilidad.
    Devuelve (token_jwt, expires_at, token_hash) — el hash se guarda en BD,
    el JWT solo se entrega al cliente.
    """
    jti = secrets.token_urlsafe(32)
    expire = _now() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    payload: Dict[str, Any] = {
        "sub": str(user_id),
        "jti": jti,
        "type": TOKEN_TYPE_REFRESH,
        "iat": int(_now().timestamp()),
        "exp": int(expire.timestamp()),
    }
    token = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    token_hash = _hash_token(jti)
    return token, expire, token_hash


def decode_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except JWTError:
        return None


def _hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def hash_refresh_jti(jti: str) -> str:
    return _hash_token(jti)
