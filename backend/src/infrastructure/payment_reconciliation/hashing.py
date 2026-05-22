"""
Hashing del input de un run de conciliacion de pagos.

El cache se basa en:
    SHA256(fecha_inicio_iso | fecha_fin_iso | sha256(pse) | sha256(efecty) | sha256(92380))

Donde fecha_inicio/fecha_fin son DERIVADAS de los archivos (no digitadas por el usuario).
Esto significa que si los 3 archivos son byte-iguales, el rango derivado tambien lo sera
y el hash sera el mismo -> cache hit.
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from pathlib import Path


CHUNK = 65536


def sha256_file(path: str | Path) -> str:
    """SHA-256 hex de un archivo, streaming (no carga todo a memoria)."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_input_hash(
    *,
    fecha_inicio: datetime,
    fecha_fin: datetime,
    pse_path: str,
    efecty_path: str,
    nine_path: str,
) -> str:
    """
    Hash deterministico. fecha_inicio/fecha_fin son derivadas del propio input,
    asi que la unica fuente de variabilidad real son los 3 archivos.
    Las fechas se incluyen igual para que un cambio en las fechas (caso edge)
    invalide el cache.
    """
    h = hashlib.sha256()
    h.update(fecha_inicio.replace(microsecond=0).isoformat().encode())
    h.update(b"|")
    h.update(fecha_fin.replace(microsecond=0).isoformat().encode())
    h.update(b"|")
    h.update(sha256_file(pse_path).encode())
    h.update(b"|")
    h.update(sha256_file(efecty_path).encode())
    h.update(b"|")
    h.update(sha256_file(nine_path).encode())
    return h.hexdigest()


def compute_files_hash(*paths: str) -> str:
    """Hash solo de archivos (sin fechas), util para comparaciones rapidas."""
    h = hashlib.sha256()
    for p in paths:
        h.update(sha256_file(p).encode())
        h.update(b"|")
    return h.hexdigest()
