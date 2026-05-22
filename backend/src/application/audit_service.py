"""
AuditService — punto unico para emitir eventos de auditoria de NEGOCIO.

Co-existe con AuditMiddleware (que loguea HTTP transversal). Este servicio captura
INTENCION semantica (la accion del dominio) con su diff de cambios.

Uso:
    audit = AuditService(db)
    audit.log(AuditEvent.USER_CREATED, actor=current_user, resource="user",
              resource_id=str(u.id), payload={"email": u.email, "role": u.role.name})

    # Con diff
    audit.log_diff(AuditEvent.USER_UPDATED, actor=current_user, resource="user",
                   resource_id=str(u.id), before={"role": "Analista"}, after={"role": "Admin"})
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, Iterable, Optional

from sqlalchemy.orm import Session

from src.infrastructure.auth.audit_events import AuditEvent, default_severity
from src.infrastructure.auth.models import AuditLogDBModel, UserDBModel

logger = logging.getLogger(__name__)

SENSITIVE_KEYS = {"password", "current_password", "new_password", "refresh_token", "access_token", "token", "hashed_password"}


def _redact(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: ("***" if k.lower() in SENSITIVE_KEYS else _redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact(v) for v in obj]
    return obj


def _diff(before: Dict[str, Any], after: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Devuelve {campo: {before: X, after: Y}} solo de campos que cambiaron."""
    out: Dict[str, Dict[str, Any]] = {}
    keys = set(before.keys()) | set(after.keys())
    for k in keys:
        b = before.get(k)
        a = after.get(k)
        if b != a:
            out[k] = {"before": _redact(b), "after": _redact(a)}
    return out


class AuditService:
    def __init__(self, db: Session):
        self.db = db

    def log(
        self,
        event: AuditEvent,
        *,
        actor: Optional[UserDBModel] = None,
        actor_email: Optional[str] = None,
        resource: Optional[str] = None,
        resource_id: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
        ip: Optional[str] = None,
        user_agent: Optional[str] = None,
        success: bool = True,
        error_message: Optional[str] = None,
        severity: Optional[str] = None,
        changes: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> None:
        """Emite el evento. Best-effort (logea pero NO levanta excepcion si falla)."""
        try:
            entry = AuditLogDBModel(
                user_id=actor.id if actor else None,
                user_email=(actor.email if actor else actor_email),
                action=event.value,           # mantenemos compat con UI que filtra por 'action'
                event_type=event.value,
                resource=resource,
                resource_id=resource_id,
                ip=ip,
                user_agent=(user_agent or "")[:512] if user_agent else None,
                payload=json.dumps(_redact(payload), default=str, ensure_ascii=False) if payload else None,
                success=success,
                error_message=error_message,
                severity=severity or default_severity(event),
                changes_json=json.dumps(changes, default=str, ensure_ascii=False) if changes else None,
            )
            self.db.add(entry)
            self.db.commit()
        except Exception:
            logger.exception("audit: no se pudo registrar evento %s", event.value)
            try:
                self.db.rollback()
            except Exception:
                pass

    def log_diff(
        self,
        event: AuditEvent,
        *,
        actor: Optional[UserDBModel],
        resource: str,
        resource_id: str,
        before: Dict[str, Any],
        after: Dict[str, Any],
        ip: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> None:
        """Versión especializada para updates: calcula diff y solo registra si cambió algo."""
        changes = _diff(before, after)
        if not changes:
            return
        self.log(
            event,
            actor=actor,
            resource=resource,
            resource_id=resource_id,
            payload={"changed_fields": list(changes.keys())},
            ip=ip,
            user_agent=user_agent,
            changes=changes,
        )
