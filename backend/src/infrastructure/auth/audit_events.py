"""
Catalogo de eventos de auditoria de NEGOCIO (no HTTP).
Permite filtrar/reportar acciones semanticas independientes del transporte.
"""

from enum import Enum


class AuditEvent(str, Enum):
    # ---- AUTH ----
    LOGIN_SUCCESS = "auth.login.success"
    LOGIN_FAILED = "auth.login.failed"          # severity WARNING
    LOGOUT = "auth.logout"
    PASSWORD_CHANGED = "auth.password.changed"
    PASSWORD_RESET_BY_ADMIN = "auth.password.reset_by_admin"   # severity WARNING
    REFRESH_REUSE_DETECTED = "auth.refresh.reuse_detected"     # severity CRITICAL
    TOKEN_REFRESHED = "auth.token.refreshed"

    # ---- USERS ----
    USER_CREATED = "users.created"
    USER_UPDATED = "users.updated"
    USER_ROLE_CHANGED = "users.role_changed"   # severity WARNING
    USER_DISABLED = "users.disabled"           # severity WARNING
    USER_ENABLED = "users.enabled"

    # ---- ROLES ----
    ROLE_CREATED = "roles.created"
    ROLE_UPDATED = "roles.updated"
    ROLE_PERMISSIONS_CHANGED = "roles.permissions_changed"

    # ---- PAYMENTS ----
    PAYMENTS_RUN_QUEUED = "payments.run.queued"
    PAYMENTS_RUN_STARTED = "payments.run.started"
    PAYMENTS_RUN_OK = "payments.run.ok"
    PAYMENTS_RUN_ERROR = "payments.run.error"          # severity WARNING
    PAYMENTS_CACHE_HIT = "payments.cache.hit"
    PAYMENTS_EXCEL_DOWNLOADED = "payments.excel.downloaded"
    PAYMENTS_NOTIFY_SENT = "payments.notify.sent"

    # ---- CONCILIATION (motor generico) ----
    CONCILIATION_RULE_CREATED = "conciliation.rule.created"
    CONCILIATION_RULE_UPDATED = "conciliation.rule.updated"
    CONCILIATION_EXECUTED = "conciliation.executed"
    SOURCE_CREATED = "sources.created"
    SOURCE_UPDATED = "sources.updated"


SEVERITY_DEFAULTS = {
    AuditEvent.LOGIN_FAILED: "WARNING",
    AuditEvent.PASSWORD_RESET_BY_ADMIN: "WARNING",
    AuditEvent.REFRESH_REUSE_DETECTED: "CRITICAL",
    AuditEvent.USER_ROLE_CHANGED: "WARNING",
    AuditEvent.USER_DISABLED: "WARNING",
    AuditEvent.PAYMENTS_RUN_ERROR: "WARNING",
}


def default_severity(event: AuditEvent) -> str:
    return SEVERITY_DEFAULTS.get(event, "INFO")
