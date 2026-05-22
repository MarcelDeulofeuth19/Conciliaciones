"""
Catalogo de permisos del sistema. Single source of truth.

Convencion: <modulo>:<recurso>:<accion>
- modulo: auth, conciliation, rules, sources, payments
- recurso: opcional, cuando el modulo tiene sub-recursos
- accion: read, write, execute, download, etc.
"""

from typing import Dict, List, NamedTuple


class PermissionDef(NamedTuple):
    name: str
    module: str
    description: str


PERMISSIONS: List[PermissionDef] = [
    # Auth / Administracion
    PermissionDef("auth:users:read", "auth", "Ver usuarios del sistema"),
    PermissionDef("auth:users:write", "auth", "Crear, editar y desactivar usuarios"),
    PermissionDef("auth:roles:read", "auth", "Ver roles y permisos"),
    PermissionDef("auth:roles:write", "auth", "Crear y editar roles personalizados"),
    PermissionDef("auth:audit:read", "auth", "Consultar el registro de auditoria"),

    # Motor de conciliacion generico (existente)
    PermissionDef("conciliation:execute", "conciliation", "Ejecutar conciliaciones manuales"),
    PermissionDef("conciliation:history:read", "conciliation", "Ver historial de conciliaciones"),

    # Reglas de conciliacion
    PermissionDef("rules:read", "rules", "Ver reglas de conciliacion"),
    PermissionDef("rules:write", "rules", "Crear, editar y eliminar reglas"),

    # Fuentes de datos
    PermissionDef("sources:read", "sources", "Ver fuentes de datos"),
    PermissionDef("sources:write", "sources", "Crear y editar fuentes de datos"),
    PermissionDef("sources:upload", "sources", "Subir archivos a fuentes"),

    # Modulo Conciliacion de Pagos (nuevo)
    PermissionDef("payments:execute", "payments", "Ejecutar conciliacion de pagos (subir archivos y correr)"),
    PermissionDef("payments:view", "payments", "Ver resultados y kpis de conciliacion de pagos"),
    PermissionDef("payments:download", "payments", "Descargar el reporte Excel"),
    PermissionDef("payments:notify", "payments", "Enviar notificaciones por correo"),
]


PERMISSION_NAMES: List[str] = [p.name for p in PERMISSIONS]


# Roles del sistema (no editables por UI)
ROLE_ADMIN = "Admin"
ROLE_ANALISTA = "Analista"
ROLE_AUDITOR = "Auditor"
ROLE_VIEWER = "Viewer"

SYSTEM_ROLES: Dict[str, Dict] = {
    ROLE_ADMIN: {
        "description": "Acceso total al sistema, incluyendo gestion de usuarios",
        "permissions": PERMISSION_NAMES,
    },
    ROLE_ANALISTA: {
        "description": "Ejecuta conciliaciones y trabaja con pagos. No administra usuarios.",
        "permissions": [
            "conciliation:execute",
            "conciliation:history:read",
            "rules:read",
            "sources:read",
            "sources:upload",
            "payments:execute",
            "payments:view",
            "payments:download",
            "payments:notify",
        ],
    },
    ROLE_AUDITOR: {
        "description": "Solo lectura + descarga de reportes + acceso a auditoria",
        "permissions": [
            "conciliation:history:read",
            "rules:read",
            "sources:read",
            "payments:view",
            "payments:download",
            "auth:audit:read",
        ],
    },
    ROLE_VIEWER: {
        "description": "Solo lectura de resultados",
        "permissions": [
            "conciliation:history:read",
            "payments:view",
        ],
    },
}
