"""
Helpers de seguridad transversales: anti-SSRF, anti-path-traversal,
sanitización de filenames. Nombrado security_helpers.py para NO colisionar
con src/infrastructure/auth/security.py (JWT/argon2).
"""
from __future__ import annotations

import ipaddress
import os
import re
import socket
import unicodedata
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from fastapi import HTTPException


# ---------------------------------------------------------------------------
# SSRF
# ---------------------------------------------------------------------------

_BLOCKED_PORTS = {0, 22, 25, 110, 135, 139, 445, 631, 1521, 6379, 9200, 11211, 27017}
_ALLOWED_HTTP_SCHEMES = {"http", "https"}
_ALLOWED_DB_SCHEMES = {"postgresql", "postgres", "postgresql+psycopg2", "mysql", "mysql+pymysql"}


def _ip_is_private(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def assert_safe_external_url(url: str, *, allow_db_schemes: bool = False) -> None:
    """Lanza HTTPException(400) si la URL apunta a red interna, metadata o
    esquema no permitido. Llamar ANTES de cualquier requests.get(url) /
    create_engine(url) con input del usuario."""
    parsed = urlparse(url)
    scheme = (parsed.scheme or "").lower()

    allowed = _ALLOWED_HTTP_SCHEMES | (_ALLOWED_DB_SCHEMES if allow_db_schemes else set())
    if scheme not in allowed:
        raise HTTPException(status_code=400, detail="scheme_not_allowed")

    host = parsed.hostname
    if not host:
        raise HTTPException(status_code=400, detail="invalid_host")

    if parsed.port is not None and parsed.port in _BLOCKED_PORTS:
        raise HTTPException(status_code=400, detail="port_not_allowed")

    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        raise HTTPException(status_code=400, detail="dns_resolution_failed")

    for info in infos:
        addr = info[4][0]
        if _ip_is_private(addr):
            raise HTTPException(status_code=400, detail="private_address_blocked")


# ---------------------------------------------------------------------------
# Path traversal / filenames
# ---------------------------------------------------------------------------

_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(name: Optional[str], *, default: str = "file") -> str:
    """Devuelve un filename seguro: sin path separators, sin '..', ASCII,
    solo [A-Za-z0-9._-], max 200 chars."""
    if not name:
        return default
    name = os.path.basename(name)
    name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    name = _FILENAME_RE.sub("_", name).strip("._")
    return (name or default)[:200]


def safe_path_under(base_dir: str, candidate: str) -> str:
    """Resuelve y verifica que `candidate` quede dentro de `base_dir`.
    Si se sale, lanza HTTPException(400). Devuelve path absoluto resuelto."""
    base = Path(base_dir).resolve()
    target = (base / candidate).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        raise HTTPException(status_code=400, detail="path_traversal_detected")
    return str(target)


# ---------------------------------------------------------------------------
# Upload size guard
# ---------------------------------------------------------------------------

async def stream_upload_to_disk(
    file_obj, target_path: str, *, max_bytes: int, chunk_size: int = 1024 * 1024
) -> int:
    """Copia el body de un UploadFile a disco con guard de tamaño.
    Lanza HTTPException(413) si excede max_bytes. Devuelve bytes escritos."""
    written = 0
    with open(target_path, "wb") as buf:
        while True:
            chunk = await file_obj.read(chunk_size)
            if not chunk:
                break
            written += len(chunk)
            if written > max_bytes:
                buf.close()
                try:
                    os.remove(target_path)
                except OSError:
                    pass
                raise HTTPException(status_code=413, detail="file_too_large")
            buf.write(chunk)
    return written
