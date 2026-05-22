"""
Casos de uso de autenticacion / autorizacion.
La capa application coordina; no toca FastAPI ni SQL directamente
(salvo a traves de los repos).
"""
from datetime import datetime
from typing import List, Optional, Tuple

from src.infrastructure.auth.repository import (
    UserRepository, RoleRepository, PermissionRepository, RefreshTokenRepository
)
from src.infrastructure.auth.models import UserDBModel, RoleDBModel
from src.infrastructure.auth.security import (
    hash_password, verify_password, create_access_token, create_refresh_token,
    decode_token, hash_refresh_jti, TOKEN_TYPE_REFRESH
)


class AuthError(Exception):
    """Error de dominio para flujos de auth."""
    def __init__(self, message: str, code: str = "auth_error"):
        super().__init__(message)
        self.code = code


def get_user_permissions(user: UserDBModel) -> List[str]:
    if not user.role or not user.role.permissions:
        return []
    return [p.name for p in user.role.permissions]


class AuthenticateUserUseCase:
    def __init__(self, users: UserRepository, refresh_tokens: RefreshTokenRepository):
        self.users = users
        self.refresh_tokens = refresh_tokens

    def execute(self, email: str, password: str, ip: Optional[str], user_agent: Optional[str]) -> Tuple[UserDBModel, str, str, int]:
        user = self.users.get_by_email(email)
        if not user:
            raise AuthError("Credenciales invalidas", code="invalid_credentials")
        if not user.is_active:
            raise AuthError("Usuario desactivado", code="user_disabled")
        if not verify_password(password, user.hashed_password):
            raise AuthError("Credenciales invalidas", code="invalid_credentials")

        permissions = get_user_permissions(user)
        access, expires_in = create_access_token(user.id, user.email, user.role.name if user.role else "", permissions)
        refresh, refresh_exp, token_hash = create_refresh_token(user.id)
        self.refresh_tokens.save(user_id=user.id, token_hash=token_hash, expires_at=refresh_exp, ip=ip, user_agent=user_agent)
        self.users.touch_login(user)
        return user, access, refresh, expires_in


class RefreshTokenUseCase:
    def __init__(self, users: UserRepository, refresh_tokens: RefreshTokenRepository):
        self.users = users
        self.refresh_tokens = refresh_tokens

    def execute(self, refresh_jwt: str, ip: Optional[str], user_agent: Optional[str]) -> Tuple[str, str, int]:
        payload = decode_token(refresh_jwt)
        if not payload or payload.get("type") != TOKEN_TYPE_REFRESH:
            raise AuthError("Refresh token invalido", code="invalid_refresh")
        jti = payload.get("jti")
        sub = payload.get("sub")
        if not jti or not sub:
            raise AuthError("Refresh token invalido", code="invalid_refresh")
        token_hash = hash_refresh_jti(jti)
        rt = self.refresh_tokens.get_by_hash(token_hash)
        if not rt:
            raise AuthError("Refresh token desconocido", code="invalid_refresh")
        if rt.revoked_at is not None:
            # token reuse — revoke todo
            self.refresh_tokens.revoke_all_for_user(rt.user_id)
            raise AuthError("Refresh token revocado", code="refresh_revoked")
        if rt.expires_at < datetime.utcnow():
            raise AuthError("Refresh token expirado", code="refresh_expired")

        user = self.users.get_by_id(rt.user_id)
        if not user or not user.is_active:
            raise AuthError("Usuario inactivo", code="user_disabled")

        # Rotacion: revocar el viejo y emitir uno nuevo
        self.refresh_tokens.revoke(rt)
        permissions = get_user_permissions(user)
        access, expires_in = create_access_token(user.id, user.email, user.role.name if user.role else "", permissions)
        new_refresh, new_exp, new_hash = create_refresh_token(user.id)
        self.refresh_tokens.save(user_id=user.id, token_hash=new_hash, expires_at=new_exp, ip=ip, user_agent=user_agent)
        return access, new_refresh, expires_in


class LogoutUseCase:
    def __init__(self, refresh_tokens: RefreshTokenRepository):
        self.refresh_tokens = refresh_tokens

    def execute(self, refresh_jwt: str) -> None:
        payload = decode_token(refresh_jwt)
        if not payload or payload.get("type") != TOKEN_TYPE_REFRESH:
            return
        jti = payload.get("jti")
        if not jti:
            return
        rt = self.refresh_tokens.get_by_hash(hash_refresh_jti(jti))
        if rt and rt.revoked_at is None:
            self.refresh_tokens.revoke(rt)


class CreateUserUseCase:
    def __init__(self, users: UserRepository, roles: RoleRepository):
        self.users = users
        self.roles = roles

    def execute(self, *, email: str, full_name: str, password: str, role_id: int, is_active: bool = True) -> UserDBModel:
        if self.users.get_by_email(email):
            raise AuthError("Ya existe un usuario con ese correo", code="email_taken")
        role = self.roles.get_by_id(role_id)
        if not role:
            raise AuthError("Rol no existe", code="role_not_found")
        return self.users.create(
            email=email,
            full_name=full_name,
            hashed_password=hash_password(password),
            role_id=role_id,
            is_active=is_active,
        )


class ChangePasswordUseCase:
    def __init__(self, users: UserRepository, refresh_tokens: RefreshTokenRepository):
        self.users = users
        self.refresh_tokens = refresh_tokens

    def execute(self, user: UserDBModel, current_password: str, new_password: str) -> None:
        if not verify_password(current_password, user.hashed_password):
            raise AuthError("Password actual incorrecta", code="bad_current_password")
        user.hashed_password = hash_password(new_password)
        user.password_changed_at = datetime.utcnow()
        self.users.update(user)
        # invalidar refresh tokens activos del usuario
        self.refresh_tokens.revoke_all_for_user(user.id)
