"""
Endpoints REST de autenticacion, administracion de usuarios/roles y auditoria.
"""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Request, Query
from sqlalchemy.orm import Session
from slowapi import Limiter
from slowapi.util import get_remote_address

# Limiter compartido — se monta al app en main.py si querés exception handler
# global; aquí lo aplicamos solo a endpoints sensibles vía decorador.
limiter = Limiter(key_func=get_remote_address)

from src.infrastructure.database import get_db
from src.infrastructure.auth.models import UserDBModel, RoleDBModel, PermissionDBModel, AuditLogDBModel
from src.infrastructure.auth.repository import (
    UserRepository, RoleRepository, PermissionRepository, RefreshTokenRepository, AuditLogRepository
)
from src.infrastructure.auth.dependencies import get_current_user, require_permission
from src.infrastructure.auth.security import hash_password
from src.application.auth.use_cases import (
    AuthenticateUserUseCase, RefreshTokenUseCase, LogoutUseCase,
    CreateUserUseCase, ChangePasswordUseCase, AuthError, get_user_permissions
)
from src.application.audit_service import AuditService
from src.infrastructure.auth.audit_events import AuditEvent
from src.domain.auth.entities import (
    LoginRequest, TokenPair, RefreshRequest, ChangePasswordRequest,
    UserCreate, UserUpdate, UserRead, UserMe, AdminResetPasswordRequest,
    RoleCreate, RoleUpdate, RoleRead, PermissionRead, AuditLogRead
)


router = APIRouter(prefix="/api/v1/auth", tags=["Auth"])


# ============================================================
# Helpers
# ============================================================
def _client_ip(req: Request) -> Optional[str]:
    xfwd = req.headers.get("x-forwarded-for")
    if xfwd:
        return xfwd.split(",")[0].strip()
    return req.client.host if req.client else None


def _user_to_read(u: UserDBModel) -> UserRead:
    return UserRead(
        id=u.id,
        email=u.email,
        full_name=u.full_name,
        is_active=u.is_active,
        role_id=u.role_id,
        role_name=u.role.name if u.role else None,
        created_at=u.created_at,
        last_login_at=u.last_login_at,
    )


def _role_to_read(r: RoleDBModel) -> RoleRead:
    return RoleRead(
        id=r.id,
        name=r.name,
        description=r.description,
        is_system=r.is_system,
        permissions=[PermissionRead.model_validate(p) for p in (r.permissions or [])],
    )


def _err(e: AuthError) -> HTTPException:
    code_map = {
        "invalid_credentials": status.HTTP_401_UNAUTHORIZED,
        "user_disabled": status.HTTP_403_FORBIDDEN,
        "invalid_refresh": status.HTTP_401_UNAUTHORIZED,
        "refresh_revoked": status.HTTP_401_UNAUTHORIZED,
        "refresh_expired": status.HTTP_401_UNAUTHORIZED,
        "email_taken": status.HTTP_409_CONFLICT,
        "role_not_found": status.HTTP_404_NOT_FOUND,
        "bad_current_password": status.HTTP_400_BAD_REQUEST,
    }
    return HTTPException(status_code=code_map.get(e.code, 400), detail={"code": e.code, "message": str(e)})


# ============================================================
# Login / Refresh / Logout / Me
# ============================================================
@router.post("/login", response_model=TokenPair)
@limiter.limit("10/minute")
def login(body: LoginRequest, request: Request, db: Session = Depends(get_db)):
    uc = AuthenticateUserUseCase(UserRepository(db), RefreshTokenRepository(db))
    audit = AuditService(db)
    ip = _client_ip(request)
    ua = request.headers.get("user-agent")
    try:
        user, access, refresh, expires_in = uc.execute(
            email=body.email, password=body.password, ip=ip, user_agent=ua,
        )
    except AuthError as e:
        audit.log(
            AuditEvent.LOGIN_FAILED,
            actor_email=body.email,
            payload={"email": body.email, "reason": e.code},
            ip=ip, user_agent=ua,
            success=False, error_message=str(e),
        )
        raise _err(e)
    audit.log(
        AuditEvent.LOGIN_SUCCESS,
        actor=user,
        ip=ip, user_agent=ua,
        payload={"role": user.role.name if user.role else None},
    )
    return TokenPair(access_token=access, refresh_token=refresh, expires_in=expires_in)


@router.post("/refresh", response_model=TokenPair)
@limiter.limit("30/minute")
def refresh_tokens(body: RefreshRequest, request: Request, db: Session = Depends(get_db)):
    uc = RefreshTokenUseCase(UserRepository(db), RefreshTokenRepository(db))
    audit = AuditService(db)
    ip = _client_ip(request)
    ua = request.headers.get("user-agent")
    try:
        access, refresh, expires_in = uc.execute(refresh_jwt=body.refresh_token, ip=ip, user_agent=ua)
    except AuthError as e:
        # Reuse detection es CRITICAL — el use case ya revocó todos los tokens
        if e.code == "refresh_revoked":
            audit.log(AuditEvent.REFRESH_REUSE_DETECTED, ip=ip, user_agent=ua, success=False, error_message=str(e))
        raise _err(e)
    audit.log(AuditEvent.TOKEN_REFRESHED, ip=ip, user_agent=ua)
    return TokenPair(access_token=access, refresh_token=refresh, expires_in=expires_in)


@router.post("/logout", status_code=204)
def logout(body: RefreshRequest, db: Session = Depends(get_db)):
    uc = LogoutUseCase(RefreshTokenRepository(db))
    uc.execute(body.refresh_token)
    return None


@router.get("/me", response_model=UserMe)
def me(current: UserDBModel = Depends(get_current_user)):
    return UserMe(
        id=current.id,
        email=current.email,
        full_name=current.full_name,
        is_active=current.is_active,
        role_id=current.role_id,
        role_name=current.role.name if current.role else None,
        created_at=current.created_at,
        last_login_at=current.last_login_at,
        permissions=get_user_permissions(current),
    )


@router.post("/change-password", status_code=204)
def change_password(body: ChangePasswordRequest, request: Request, current: UserDBModel = Depends(get_current_user), db: Session = Depends(get_db)):
    uc = ChangePasswordUseCase(UserRepository(db), RefreshTokenRepository(db))
    try:
        uc.execute(current, body.current_password, body.new_password)
    except AuthError as e:
        raise _err(e)
    AuditService(db).log(
        AuditEvent.PASSWORD_CHANGED, actor=current,
        ip=_client_ip(request), user_agent=request.headers.get("user-agent"),
    )
    return None


# ============================================================
# Users (admin)
# ============================================================
@router.get("/users", response_model=dict)
def list_users(
    page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=200),
    _: UserDBModel = Depends(require_permission("auth:users:read")),
    db: Session = Depends(get_db),
):
    items, total = UserRepository(db).list_users(skip=(page - 1) * size, limit=size)
    return {"items": [_user_to_read(u).model_dump() for u in items], "total": total, "page": page, "size": size}


@router.post("/users", response_model=UserRead, status_code=201)
def create_user(
    body: UserCreate, request: Request,
    actor: UserDBModel = Depends(require_permission("auth:users:write")),
    db: Session = Depends(get_db),
):
    uc = CreateUserUseCase(UserRepository(db), RoleRepository(db))
    try:
        u = uc.execute(
            email=body.email, full_name=body.full_name, password=body.password,
            role_id=body.role_id, is_active=body.is_active,
        )
    except AuthError as e:
        raise _err(e)
    AuditService(db).log(
        AuditEvent.USER_CREATED, actor=actor, resource="user", resource_id=str(u.id),
        payload={"email": u.email, "role": u.role.name if u.role else None, "is_active": u.is_active},
        ip=_client_ip(request), user_agent=request.headers.get("user-agent"),
    )
    return _user_to_read(u)


@router.put("/users/{user_id}", response_model=UserRead)
def update_user(
    user_id: int, body: UserUpdate, request: Request,
    actor: UserDBModel = Depends(require_permission("auth:users:write")),
    db: Session = Depends(get_db),
):
    repo = UserRepository(db)
    u = repo.get_by_id(user_id)
    if not u:
        raise HTTPException(status_code=404, detail="Usuario no existe")
    before = {"full_name": u.full_name, "role_id": u.role_id, "role_name": u.role.name if u.role else None, "is_active": u.is_active}
    if body.full_name is not None:
        u.full_name = body.full_name
    if body.role_id is not None:
        role = RoleRepository(db).get_by_id(body.role_id)
        if not role:
            raise HTTPException(status_code=404, detail="Rol no existe")
        u.role_id = body.role_id
    if body.is_active is not None:
        u.is_active = body.is_active
    repo.update(u)
    after = {"full_name": u.full_name, "role_id": u.role_id, "role_name": u.role.name if u.role else None, "is_active": u.is_active}

    audit = AuditService(db)
    ip = _client_ip(request); ua = request.headers.get("user-agent")
    # Eventos especializados
    if before["role_id"] != after["role_id"]:
        audit.log(
            AuditEvent.USER_ROLE_CHANGED, actor=actor, resource="user", resource_id=str(u.id),
            changes={"role": {"before": before["role_name"], "after": after["role_name"]}},
            ip=ip, user_agent=ua,
        )
    if before["is_active"] is True and after["is_active"] is False:
        audit.log(AuditEvent.USER_DISABLED, actor=actor, resource="user", resource_id=str(u.id), ip=ip, user_agent=ua)
    elif before["is_active"] is False and after["is_active"] is True:
        audit.log(AuditEvent.USER_ENABLED, actor=actor, resource="user", resource_id=str(u.id), ip=ip, user_agent=ua)
    audit.log_diff(
        AuditEvent.USER_UPDATED, actor=actor, resource="user", resource_id=str(u.id),
        before=before, after=after, ip=ip, user_agent=ua,
    )
    return _user_to_read(u)


@router.post("/users/{user_id}/reset-password", status_code=204)
def admin_reset_password(
    user_id: int, body: AdminResetPasswordRequest, request: Request,
    actor: UserDBModel = Depends(require_permission("auth:users:write")),
    db: Session = Depends(get_db),
):
    repo = UserRepository(db)
    u = repo.get_by_id(user_id)
    if not u:
        raise HTTPException(status_code=404, detail="Usuario no existe")

    # Hardening: solo un Admin puede resetear la password de otro Admin
    # (un Analista con auth:users:write no puede tomar control del super-admin).
    target_role = (u.role.name if u.role else "") or ""
    actor_role = (actor.role.name if actor.role else "") or ""
    if target_role == "Admin" and actor_role != "Admin":
        raise HTTPException(status_code=403, detail="admin_can_only_be_reset_by_admin")

    u.hashed_password = hash_password(body.new_password)
    repo.update(u)
    RefreshTokenRepository(db).revoke_all_for_user(u.id)
    AuditService(db).log(
        AuditEvent.PASSWORD_RESET_BY_ADMIN, actor=actor, resource="user", resource_id=str(u.id),
        payload={"target_email": u.email, "target_role": target_role},
        ip=_client_ip(request), user_agent=request.headers.get("user-agent"),
    )
    return None


# ============================================================
# Roles & Permissions
# ============================================================
@router.get("/roles", response_model=List[RoleRead])
def list_roles(
    _: UserDBModel = Depends(require_permission("auth:roles:read")),
    db: Session = Depends(get_db),
):
    return [_role_to_read(r) for r in RoleRepository(db).list_roles()]


@router.post("/roles", response_model=RoleRead, status_code=201)
def create_role(
    body: RoleCreate, request: Request,
    actor: UserDBModel = Depends(require_permission("auth:roles:write")),
    db: Session = Depends(get_db),
):
    repo = RoleRepository(db)
    if repo.get_by_name(body.name):
        raise HTTPException(status_code=409, detail="Ya existe un rol con ese nombre")
    perms = PermissionRepository(db).get_by_ids(body.permission_ids)
    r = repo.create(name=body.name, description=body.description, is_system=False, permissions=perms)
    AuditService(db).log(
        AuditEvent.ROLE_CREATED, actor=actor, resource="role", resource_id=str(r.id),
        payload={"name": r.name, "permissions": [p.name for p in r.permissions]},
        ip=_client_ip(request), user_agent=request.headers.get("user-agent"),
    )
    return _role_to_read(r)


@router.put("/roles/{role_id}", response_model=RoleRead)
def update_role(
    role_id: int, body: RoleUpdate, request: Request,
    actor: UserDBModel = Depends(require_permission("auth:roles:write")),
    db: Session = Depends(get_db),
):
    repo = RoleRepository(db)
    r = repo.get_by_id(role_id)
    if not r:
        raise HTTPException(status_code=404, detail="Rol no existe")
    if r.is_system and body.permission_ids is not None:
        raise HTTPException(status_code=400, detail="No puedes modificar permisos de un rol del sistema")
    before_desc = r.description
    before_perms = sorted([p.name for p in r.permissions])
    if body.description is not None:
        r.description = body.description
    if body.permission_ids is not None:
        perms = PermissionRepository(db).get_by_ids(body.permission_ids)
        repo.update_permissions(r, perms)
    db.commit()
    db.refresh(r)
    after_perms = sorted([p.name for p in r.permissions])

    audit = AuditService(db)
    ip = _client_ip(request); ua = request.headers.get("user-agent")
    if before_perms != after_perms:
        added = sorted(set(after_perms) - set(before_perms))
        removed = sorted(set(before_perms) - set(after_perms))
        audit.log(
            AuditEvent.ROLE_PERMISSIONS_CHANGED, actor=actor, resource="role", resource_id=str(r.id),
            payload={"role": r.name},
            changes={"permissions": {"added": added, "removed": removed}},
            ip=ip, user_agent=ua,
        )
    audit.log_diff(
        AuditEvent.ROLE_UPDATED, actor=actor, resource="role", resource_id=str(r.id),
        before={"description": before_desc}, after={"description": r.description},
        ip=ip, user_agent=ua,
    )
    return _role_to_read(r)


@router.get("/permissions", response_model=List[PermissionRead])
def list_permissions(
    _: UserDBModel = Depends(require_permission("auth:roles:read")),
    db: Session = Depends(get_db),
):
    return [PermissionRead.model_validate(p) for p in PermissionRepository(db).list_all()]


# ============================================================
# Audit logs
# ============================================================
@router.get("/audit", response_model=dict)
def list_audit(
    page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=200),
    user_id: Optional[int] = None, action: Optional[str] = None,
    event_type: Optional[str] = None, severity: Optional[str] = None,
    fecha_inicio: Optional[str] = None, fecha_fin: Optional[str] = None,
    _: UserDBModel = Depends(require_permission("auth:audit:read")),
    db: Session = Depends(get_db),
):
    from datetime import datetime as _dt
    q = db.query(AuditLogDBModel)
    if user_id is not None:
        q = q.filter(AuditLogDBModel.user_id == user_id)
    if action:
        q = q.filter(AuditLogDBModel.action.like(f"%{action}%"))
    if event_type:
        q = q.filter(AuditLogDBModel.event_type == event_type)
    if severity:
        q = q.filter(AuditLogDBModel.severity == severity)
    if fecha_inicio:
        try:
            q = q.filter(AuditLogDBModel.created_at >= _dt.fromisoformat(fecha_inicio.replace("Z", "+00:00")))
        except ValueError:
            pass
    if fecha_fin:
        try:
            q = q.filter(AuditLogDBModel.created_at <= _dt.fromisoformat(fecha_fin.replace("Z", "+00:00")))
        except ValueError:
            pass
    total = q.count()
    items = q.order_by(AuditLogDBModel.created_at.desc()).offset((page - 1) * size).limit(size).all()
    import json as _json
    return {
        "items": [{
            "id": i.id, "user_id": i.user_id, "user_email": i.user_email,
            "action": i.action, "event_type": i.event_type, "severity": i.severity,
            "resource": i.resource, "resource_id": i.resource_id,
            "method": i.method, "path": i.path, "status_code": i.status_code,
            "ip": i.ip, "success": i.success, "error_message": i.error_message,
            "changes": _json.loads(i.changes_json) if i.changes_json else None,
            "payload": _json.loads(i.payload) if i.payload else None,
            "created_at": i.created_at,
        } for i in items],
        "total": total, "page": page, "size": size,
    }
