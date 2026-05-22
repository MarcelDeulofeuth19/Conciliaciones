"""
Dependencias FastAPI para autenticacion y autorizacion.

Uso tipico:
    from src.infrastructure.auth.dependencies import require_permission

    @router.get(...)
    def endpoint(user = Depends(require_permission("payments:view"))):
        ...
"""

from typing import Callable, Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from src.infrastructure.database import get_db
from src.infrastructure.auth.models import UserDBModel
from src.infrastructure.auth.repository import UserRepository
from src.infrastructure.auth.security import decode_token, TOKEN_TYPE_ACCESS
from src.application.auth.use_cases import get_user_permissions


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)


def get_current_user(
    token: Optional[str] = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> UserDBModel:
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="No autenticado",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_token(token)
    if not payload or payload.get("type") != TOKEN_TYPE_ACCESS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token invalido",
            headers={"WWW-Authenticate": "Bearer"},
        )
    sub = payload.get("sub")
    if not sub:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token sin sujeto")
    try:
        user_id = int(sub)
    except (TypeError, ValueError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token invalido")

    user = UserRepository(db).get_by_id(user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Usuario no existe")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Usuario desactivado")
    return user


def require_permission(permission: str) -> Callable[..., UserDBModel]:
    """Factory de dependencia que verifica que el usuario tiene un permiso especifico."""

    def _checker(user: UserDBModel = Depends(get_current_user)) -> UserDBModel:
        perms = set(get_user_permissions(user))
        if permission not in perms:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permiso requerido: {permission}",
            )
        return user

    return _checker


def require_any_permission(*permissions: str) -> Callable[..., UserDBModel]:
    """Permite el paso si el usuario tiene CUALQUIERA de los permisos listados."""

    def _checker(user: UserDBModel = Depends(get_current_user)) -> UserDBModel:
        perms = set(get_user_permissions(user))
        if not perms.intersection(permissions):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requiere uno de: {', '.join(permissions)}",
            )
        return user

    return _checker
