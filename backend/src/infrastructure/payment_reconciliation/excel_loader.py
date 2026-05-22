"""
Lector flexible de los 3 archivos corresponsales.

Estrategia: leer la primera hoja por defecto. Si el archivo tiene
multiples hojas, intentar elegir la que coincide con el nombre conocido
('PSE', 'EFECTY', '92380'). Soporta archivos sin encabezados (92380) o con.

Mapeo posicional como fallback (basado en las posiciones del macro VBA):
- PSE:    A=CUS, B=Valor, F=Fecha, P=Cedula  (cols 0,1,5,15)
- EFECTY: E=Valor, G=Fecha, L=Cedula         (cols 4,6,11)
- 92380:  A=Fecha (DDMMYYYY entero), E=Cedula, G=Valor (cols 0,4,6)
"""

import logging
from typing import Optional

import pandas as pd

logger = logging.getLogger(__name__)


def _pick_sheet(xlsx_path: str, prefer: str) -> Optional[str]:
    xls = pd.ExcelFile(xlsx_path)
    if prefer in xls.sheet_names:
        return prefer
    # busqueda flexible
    norm = lambda s: s.replace(" ", "").replace("_", "").upper()
    target = norm(prefer)
    for s in xls.sheet_names:
        if norm(s) == target:
            return s
    return xls.sheet_names[0] if xls.sheet_names else None


def load_pse(path: str) -> pd.DataFrame:
    """Devuelve DataFrame con columnas: CUS, Valor, Fecha, Cedula (renombradas si hace falta)."""
    sheet = _pick_sheet(path, "PSE")
    df = pd.read_excel(path, sheet_name=sheet, header=0)
    df = _ensure_pse_columns(df)
    logger.info("PSE cargado: %d filas", len(df))
    return df


def _ensure_pse_columns(df: pd.DataFrame) -> pd.DataFrame:
    # Si los nombres ya estan, devolverlos
    needed = {"CUS", "Valor", "Fecha", "Cedula"}
    if needed.issubset(set(df.columns)):
        return df
    # Mapeo posicional segun macro: A=0, B=1, F=5, P=15
    n = len(df.columns)
    if n < 16:
        raise ValueError(f"PSE: archivo con {n} columnas, se esperan al menos 16 (col P para cedula)")
    df = df.copy()
    df = df.rename(columns={
        df.columns[0]: "CUS",
        df.columns[1]: "Valor",
        df.columns[5]: "Fecha",
        df.columns[15]: "Cedula",
    })
    return df


def load_efecty(path: str) -> pd.DataFrame:
    sheet = _pick_sheet(path, "EFECTY")
    df = pd.read_excel(path, sheet_name=sheet, header=0)
    df = _ensure_efecty_columns(df)
    logger.info("EFECTY cargado: %d filas", len(df))
    return df


def _ensure_efecty_columns(df: pd.DataFrame) -> pd.DataFrame:
    needed = {"Valor", "Fecha", "Cedula"}
    if needed.issubset(set(df.columns)):
        return df
    n = len(df.columns)
    if n < 12:
        raise ValueError(f"EFECTY: archivo con {n} columnas, se esperan al menos 12 (col L para cedula)")
    df = df.copy()
    df = df.rename(columns={
        df.columns[4]: "Valor",
        df.columns[6]: "Fecha",
        df.columns[11]: "Cedula",
    })
    return df


def load_92380(path: str) -> pd.DataFrame:
    """92380 no tiene encabezado en el macro original."""
    sheet = _pick_sheet(path, "92380")
    # Probar con header=None primero (como el macro)
    df = pd.read_excel(path, sheet_name=sheet, header=None)
    n = len(df.columns)
    if n < 7:
        raise ValueError(f"92380: archivo con {n} columnas, se esperan al menos 7")
    df = df.copy()
    df = df.rename(columns={0: "Fecha", 4: "Cedula", 6: "Valor"})
    logger.info("92380 cargado: %d filas", len(df))
    return df
