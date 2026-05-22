"""
Seed inicial: permisos, roles del sistema y usuario admin.
Idempotente: se ejecuta en cada startup. Solo crea lo que no existe.
"""

import logging
from sqlalchemy.orm import Session

from src.infrastructure.database import settings
from src.infrastructure.auth.models import UserDBModel, RoleDBModel, PermissionDBModel
from src.infrastructure.auth.permissions_catalog import PERMISSIONS, SYSTEM_ROLES, ROLE_ADMIN
from src.infrastructure.auth.security import hash_password

logger = logging.getLogger(__name__)


def seed_permissions(db: Session) -> dict[str, PermissionDBModel]:
    existing = {p.name: p for p in db.query(PermissionDBModel).all()}
    for pdef in PERMISSIONS:
        if pdef.name not in existing:
            p = PermissionDBModel(name=pdef.name, description=pdef.description, module=pdef.module)
            db.add(p)
            existing[pdef.name] = p
        else:
            # mantener descripcion/modulo en sincronia con catalogo
            p = existing[pdef.name]
            if p.description != pdef.description or p.module != pdef.module:
                p.description = pdef.description
                p.module = pdef.module
    db.commit()
    return {p.name: p for p in db.query(PermissionDBModel).all()}


def seed_roles(db: Session, perms_by_name: dict[str, PermissionDBModel]) -> dict[str, RoleDBModel]:
    existing = {r.name: r for r in db.query(RoleDBModel).all()}
    for name, conf in SYSTEM_ROLES.items():
        target_perms = [perms_by_name[p] for p in conf["permissions"] if p in perms_by_name]
        if name not in existing:
            r = RoleDBModel(name=name, description=conf["description"], is_system=True)
            r.permissions = target_perms
            db.add(r)
            existing[name] = r
        else:
            r = existing[name]
            r.description = conf["description"]
            r.is_system = True
            # sincronizar permisos del rol del sistema con el catalogo
            current = {p.name for p in r.permissions}
            desired = set(conf["permissions"])
            if current != desired:
                r.permissions = target_perms
    db.commit()
    return {r.name: r for r in db.query(RoleDBModel).all()}


def seed_admin_user(db: Session, roles_by_name: dict[str, RoleDBModel]) -> None:
    existing = db.query(UserDBModel).filter(UserDBModel.email == settings.ADMIN_EMAIL.lower()).first()
    if existing:
        return
    admin_role = roles_by_name.get(ROLE_ADMIN)
    if not admin_role:
        logger.error("No se pudo crear admin: rol Admin no existe")
        return
    user = UserDBModel(
        email=settings.ADMIN_EMAIL.lower(),
        full_name=settings.ADMIN_FULL_NAME,
        hashed_password=hash_password(settings.ADMIN_INITIAL_PASSWORD),
        role_id=admin_role.id,
        is_active=True,
    )
    db.add(user)
    db.commit()
    logger.warning(
        "Usuario admin creado: %s (cambia la password en el primer login)", settings.ADMIN_EMAIL
    )


def run_bootstrap(db: Session) -> None:
    perms = seed_permissions(db)
    roles = seed_roles(db, perms)
    seed_admin_user(db, roles)
