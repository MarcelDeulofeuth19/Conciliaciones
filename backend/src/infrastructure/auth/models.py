from sqlalchemy import (
    Column, Integer, String, DateTime, Boolean, ForeignKey, Table, Text, Index, UniqueConstraint
)
from sqlalchemy.orm import relationship
from datetime import datetime
from src.infrastructure.database import Base


role_permissions = Table(
    "role_permissions",
    Base.metadata,
    Column("role_id", Integer, ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True),
    Column("permission_id", Integer, ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True),
)


class RoleDBModel(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(64), unique=True, nullable=False, index=True)
    description = Column(String(255), nullable=True)
    is_system = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    permissions = relationship("PermissionDBModel", secondary=role_permissions, back_populates="roles", lazy="selectin")
    users = relationship("UserDBModel", back_populates="role")


class PermissionDBModel(Base):
    __tablename__ = "permissions"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(128), unique=True, nullable=False, index=True)
    description = Column(String(255), nullable=True)
    module = Column(String(64), nullable=False, index=True)

    roles = relationship("RoleDBModel", secondary=role_permissions, back_populates="permissions")


class UserDBModel(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String(255), unique=True, nullable=False, index=True)
    full_name = Column(String(255), nullable=False)
    hashed_password = Column(String(255), nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    role_id = Column(Integer, ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    last_login_at = Column(DateTime, nullable=True)
    password_changed_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    role = relationship("RoleDBModel", back_populates="users", lazy="joined")
    refresh_tokens = relationship("RefreshTokenDBModel", back_populates="user", cascade="all, delete-orphan")


class RefreshTokenDBModel(Base):
    __tablename__ = "refresh_tokens"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(255), unique=True, nullable=False, index=True)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    ip = Column(String(64), nullable=True)
    user_agent = Column(String(512), nullable=True)

    user = relationship("UserDBModel", back_populates="refresh_tokens")


class AuditLogDBModel(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    user_email = Column(String(255), nullable=True)
    action = Column(String(128), nullable=False, index=True)
    resource = Column(String(128), nullable=True, index=True)
    resource_id = Column(String(64), nullable=True)
    method = Column(String(16), nullable=True)
    path = Column(String(512), nullable=True)
    status_code = Column(Integer, nullable=True)
    ip = Column(String(64), nullable=True)
    user_agent = Column(String(512), nullable=True)
    payload = Column(Text, nullable=True)
    success = Column(Boolean, default=True, nullable=False)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    # Audit de negocio (capa semantica, opcional)
    event_type = Column(String(64), nullable=True, index=True)   # ej: auth.login.success, payments.run.executed
    severity = Column(String(16), nullable=False, default="INFO", index=True)  # INFO | WARNING | CRITICAL
    changes_json = Column(Text, nullable=True)  # JSON con el diff before/after

    __table_args__ = (
        Index("ix_audit_logs_user_action", "user_id", "action"),
        Index("ix_audit_logs_created_action", "created_at", "action"),
    )
