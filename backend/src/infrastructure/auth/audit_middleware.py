"""
Middleware ASGI que registra cada request mutante (POST/PUT/PATCH/DELETE)
en la tabla audit_logs. Sin bloquear el response: la escritura es best-effort.
"""

import json
import logging
from typing import Optional

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from src.infrastructure.database import SessionLocal
from src.infrastructure.auth.models import AuditLogDBModel
from src.infrastructure.auth.security import decode_token, TOKEN_TYPE_ACCESS

logger = logging.getLogger(__name__)

MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# Rutas que NO queremos auditar (ruido)
SKIP_PATHS = {"/health"}
# Limite de tamaño del payload guardado
MAX_PAYLOAD_BYTES = 4096
# Campos sensibles a redactar. Match por substring case-insensitive (cubre
# 'password', 'Password', 'pwd', 'currentPassword', 'api_key', 'secret_token', etc.)
SENSITIVE_KEY_PATTERNS = (
    "password", "pwd", "secret", "token", "api_key", "apikey",
    "authorization", "auth_header", "session",
)


def _is_sensitive(key: str) -> bool:
    k = key.lower()
    return any(pat in k for pat in SENSITIVE_KEY_PATTERNS)


def _redact(obj):
    if isinstance(obj, dict):
        return {k: ("***" if _is_sensitive(k) else _redact(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact(x) for x in obj]
    return obj


def _client_ip(req: Request) -> Optional[str]:
    xfwd = req.headers.get("x-forwarded-for")
    if xfwd:
        return xfwd.split(",")[0].strip()
    return req.client.host if req.client else None


def _extract_user(request: Request) -> tuple[Optional[int], Optional[str]]:
    auth = request.headers.get("authorization") or ""
    if not auth.lower().startswith("bearer "):
        return None, None
    token = auth.split(" ", 1)[1].strip()
    payload = decode_token(token)
    if not payload or payload.get("type") != TOKEN_TYPE_ACCESS:
        return None, None
    sub = payload.get("sub")
    email = payload.get("email")
    try:
        return (int(sub) if sub else None, email)
    except (TypeError, ValueError):
        return None, email


class AuditMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        method = request.method.upper()
        path = request.url.path
        should_audit = method in MUTATING_METHODS and path not in SKIP_PATHS

        payload_str: Optional[str] = None
        if should_audit and request.headers.get("content-type", "").startswith("application/json"):
            try:
                body = await request.body()
                if body:
                    parsed = json.loads(body.decode("utf-8"))
                    redacted = _redact(parsed)
                    payload_str = json.dumps(redacted, ensure_ascii=False, default=str)
                    if len(payload_str) > MAX_PAYLOAD_BYTES:
                        payload_str = payload_str[:MAX_PAYLOAD_BYTES] + "...(truncated)"

                # re-inyectar body para downstream
                async def _receive():
                    return {"type": "http.request", "body": body, "more_body": False}

                request._receive = _receive  # type: ignore[attr-defined]
            except Exception:
                payload_str = None

        error_msg: Optional[str] = None
        response: Optional[Response] = None
        try:
            response = await call_next(request)
        except Exception as exc:
            error_msg = repr(exc)
            raise
        finally:
            if should_audit:
                try:
                    user_id, user_email = _extract_user(request)
                    status_code = response.status_code if response else 500
                    success = response is not None and 200 <= status_code < 400
                    severity = (
                        "CRITICAL" if status_code >= 500
                        else "WARNING" if status_code >= 400
                        else "INFO"
                    )
                    db = SessionLocal()
                    try:
                        log = AuditLogDBModel(
                            user_id=user_id,
                            user_email=user_email,
                            action=f"{method} {path}",
                            event_type="http.request",
                            severity=severity,
                            method=method,
                            path=path[:512],
                            status_code=status_code,
                            ip=_client_ip(request),
                            user_agent=(request.headers.get("user-agent") or "")[:512],
                            payload=payload_str,
                            success=success,
                            error_message=error_msg,
                        )
                        db.add(log)
                        db.commit()
                    finally:
                        db.close()
                except Exception:
                    logger.exception("No se pudo escribir audit log")

        return response
