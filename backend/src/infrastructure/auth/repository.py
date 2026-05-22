from typing import List, Optional
from datetime import datetime
from sqlalchemy.orm import Session

from src.infrastructure.auth.models import (
    UserDBModel, RoleDBModel, PermissionDBModel, RefreshTokenDBModel, AuditLogDBModel
)


class UserRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_email(self, email: str) -> Optional[UserDBModel]:
        return self.db.query(UserDBModel).filter(UserDBModel.email == email.lower()).first()

    def get_by_id(self, user_id: int) -> Optional[UserDBModel]:
        return self.db.query(UserDBModel).filter(UserDBModel.id == user_id).first()

    def list_users(self, skip: int = 0, limit: int = 100) -> tuple[List[UserDBModel], int]:
        q = self.db.query(UserDBModel)
        total = q.count()
        items = q.order_by(UserDBModel.created_at.desc()).offset(skip).limit(limit).all()
        return items, total

    def create(self, *, email: str, full_name: str, hashed_password: str, role_id: int, is_active: bool = True) -> UserDBModel:
        u = UserDBModel(
            email=email.lower(),
            full_name=full_name,
            hashed_password=hashed_password,
            role_id=role_id,
            is_active=is_active,
        )
        self.db.add(u)
        self.db.commit()
        self.db.refresh(u)
        return u

    def update(self, user: UserDBModel) -> UserDBModel:
        self.db.commit()
        self.db.refresh(user)
        return user

    def touch_login(self, user: UserDBModel) -> None:
        user.last_login_at = datetime.utcnow()
        self.db.commit()


class RoleRepository:
    def __init__(self, db: Session):
        self.db = db

    def get_by_name(self, name: str) -> Optional[RoleDBModel]:
        return self.db.query(RoleDBModel).filter(RoleDBModel.name == name).first()

    def get_by_id(self, role_id: int) -> Optional[RoleDBModel]:
        return self.db.query(RoleDBModel).filter(RoleDBModel.id == role_id).first()

    def list_roles(self) -> List[RoleDBModel]:
        return self.db.query(RoleDBModel).order_by(RoleDBModel.name).all()

    def create(self, *, name: str, description: Optional[str], is_system: bool = False, permissions: List[PermissionDBModel]) -> RoleDBModel:
        r = RoleDBModel(name=name, description=description, is_system=is_system)
        r.permissions = permissions
        self.db.add(r)
        self.db.commit()
        self.db.refresh(r)
        return r

    def update_permissions(self, role: RoleDBModel, permissions: List[PermissionDBModel]) -> RoleDBModel:
        role.permissions = permissions
        self.db.commit()
        self.db.refresh(role)
        return role


class PermissionRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_all(self) -> List[PermissionDBModel]:
        return self.db.query(PermissionDBModel).order_by(PermissionDBModel.module, PermissionDBModel.name).all()

    def get_by_name(self, name: str) -> Optional[PermissionDBModel]:
        return self.db.query(PermissionDBModel).filter(PermissionDBModel.name == name).first()

    def get_by_ids(self, ids: List[int]) -> List[PermissionDBModel]:
        if not ids:
            return []
        return self.db.query(PermissionDBModel).filter(PermissionDBModel.id.in_(ids)).all()

    def upsert(self, name: str, description: str, module: str) -> PermissionDBModel:
        existing = self.get_by_name(name)
        if existing:
            if existing.description != description or existing.module != module:
                existing.description = description
                existing.module = module
                self.db.commit()
            return existing
        p = PermissionDBModel(name=name, description=description, module=module)
        self.db.add(p)
        self.db.commit()
        self.db.refresh(p)
        return p


class RefreshTokenRepository:
    def __init__(self, db: Session):
        self.db = db

    def save(self, *, user_id: int, token_hash: str, expires_at: datetime, ip: Optional[str], user_agent: Optional[str]) -> RefreshTokenDBModel:
        rt = RefreshTokenDBModel(
            user_id=user_id, token_hash=token_hash, expires_at=expires_at, ip=ip, user_agent=user_agent
        )
        self.db.add(rt)
        self.db.commit()
        self.db.refresh(rt)
        return rt

    def get_by_hash(self, token_hash: str) -> Optional[RefreshTokenDBModel]:
        return self.db.query(RefreshTokenDBModel).filter(RefreshTokenDBModel.token_hash == token_hash).first()

    def revoke(self, rt: RefreshTokenDBModel) -> None:
        rt.revoked_at = datetime.utcnow()
        self.db.commit()

    def revoke_all_for_user(self, user_id: int) -> None:
        self.db.query(RefreshTokenDBModel).filter(
            RefreshTokenDBModel.user_id == user_id,
            RefreshTokenDBModel.revoked_at.is_(None),
        ).update({"revoked_at": datetime.utcnow()})
        self.db.commit()


class AuditLogRepository:
    def __init__(self, db: Session):
        self.db = db

    def write(self, log: AuditLogDBModel) -> None:
        self.db.add(log)
        self.db.commit()

    def list(self, *, skip: int = 0, limit: int = 50, user_id: Optional[int] = None, action: Optional[str] = None) -> tuple[List[AuditLogDBModel], int]:
        q = self.db.query(AuditLogDBModel)
        if user_id is not None:
            q = q.filter(AuditLogDBModel.user_id == user_id)
        if action:
            q = q.filter(AuditLogDBModel.action.like(f"%{action}%"))
        total = q.count()
        items = q.order_by(AuditLogDBModel.created_at.desc()).offset(skip).limit(limit).all()
        return items, total
