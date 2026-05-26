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
import os
from typing import Optional

import pandas as pd

from src.infrastructure.database import settings

logger = logging.getLogger(__name__)


def _assert_excel_safe(path: str) -> None:
    """Verifica que el archivo no exceda MAX_UPLOAD_SIZE y exista.
    Mitiga zip-bombs limitando el tamaño del archivo descomprimido en disco
    + nrows en cada read_excel."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"excel_not_found: {path}")
    size = os.path.getsize(path)
    if size > settings.MAX_UPLOAD_SIZE:
        raise ValueError(f"excel_too_large: {size} bytes > {settings.MAX_UPLOAD_SIZE}")


def _pick_sheet(xlsx_path: str, prefer: str) -> Optional[str]:
    _assert_excel_safe(xlsx_path)
    # 'with' cierra el archivo y evita doble-open (openpyxl re-abre internally)
    with pd.ExcelFile(xlsx_path, engine="openpyxl") as xls:
        names = list(xls.sheet_names)
    if prefer in names:
        return prefer
    norm = lambda s: s.replace(" ", "").replace("_", "").upper()
    target = norm(prefer)
    for s in names:
        if norm(s) == target:
            return s
    return names[0] if names else None


def load_pse(path: str) -> pd.DataFrame:
    sheet = _pick_sheet(path, "PSE")
    df = pd.read_excel(path, sheet_name=sheet, header=0, engine="openpyxl", nrows=settings.MAX_EXCEL_ROWS)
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
    df = pd.read_excel(path, sheet_name=sheet, header=0, engine="openpyxl", nrows=settings.MAX_EXCEL_ROWS)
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
    df = pd.read_excel(path, sheet_name=sheet, header=None, engine="openpyxl", nrows=settings.MAX_EXCEL_ROWS)
    n = len(df.columns)
    if n < 7:
        raise ValueError(f"92380: archivo con {n} columnas, se esperan al menos 7")
    df = df.copy()
    df = df.rename(columns={0: "Fecha", 4: "Cedula", 6: "Valor"})
    logger.info("92380 cargado: %d filas", len(df))
    return df


# ============================================================
# Internas (Pagos phone / twist 1 / Twist 2) — equivalentes a las hojas
# del macro VBA. Mapeo posicional segun los CXX usados por la macro en
# LlenarInversa / ConciliarPSE.
#
# Pagos phone BO (97)  -> cedula=E(4), cus=C(2), valor=G(6), fecha=J(9), contrato=F(5)
# Pagos twist 1        -> idem (mismas columnas)
# Pagos Twist 2 BO (5) -> cedula=F(5), cus=B(1), valor=G(6), fecha=H(7), contrato=A(0)
# ============================================================


def _load_pagos_phone_tw1(path: str, prefer_sheet: str) -> pd.DataFrame:
    sheet = _pick_sheet(path, prefer_sheet)
    df = pd.read_excel(path, sheet_name=sheet, header=0, engine="openpyxl", nrows=settings.MAX_EXCEL_ROWS)
    # Si el archivo ya viene con las columnas normalizadas, devolverlas tal cual
    needed = {"contrato", "cus", "nro_documento", "valor_recibido", "fecha_recepcion"}
    if needed.issubset(set(df.columns)):
        if "tipo_pago" not in df.columns:
            df = df.copy()
            df["tipo_pago"] = ""
        return df
    # Mapeo posicional segun macro VBA
    n = len(df.columns)
    if n < 10:
        raise ValueError(f"{prefer_sheet}: archivo con {n} columnas, se esperan al menos 10 (col J para fecha)")
    df = df.copy()
    df = df.rename(columns={
        df.columns[2]: "cus",
        df.columns[4]: "nro_documento",
        df.columns[5]: "contrato",
        df.columns[6]: "valor_recibido",
        df.columns[9]: "fecha_recepcion",
    })
    if "tipo_pago" not in df.columns:
        df["tipo_pago"] = ""
    return df


def load_pagos_phone(path: str) -> pd.DataFrame:
    df = _load_pagos_phone_tw1(path, "Pagos phone  BO (97)")
    logger.info("Pagos phone cargado: %d filas", len(df))
    return df


def load_pagos_twist1(path: str) -> pd.DataFrame:
    df = _load_pagos_phone_tw1(path, "Pagos twist  1")
    logger.info("Pagos twist 1 cargado: %d filas", len(df))
    return df


def load_pagos_tw2(path: str) -> pd.DataFrame:
    sheet = _pick_sheet(path, "Pagos Twist 2  BO (5)")
    df = pd.read_excel(path, sheet_name=sheet, header=0, engine="openpyxl", nrows=settings.MAX_EXCEL_ROWS)
    needed = {"contrato_id", "cus", "documento", "monto", "fecha_pago"}
    if needed.issubset(set(df.columns)):
        if "fuente_recaudo" not in df.columns:
            df = df.copy()
            df["fuente_recaudo"] = ""
        return df
    n = len(df.columns)
    if n < 8:
        raise ValueError(f"Pagos TW2: archivo con {n} columnas, se esperan al menos 8 (col H para fecha)")
    df = df.copy()
    df = df.rename(columns={
        df.columns[0]: "contrato_id",
        df.columns[1]: "cus",
        df.columns[5]: "documento",
        df.columns[6]: "monto",
        df.columns[7]: "fecha_pago",
    })
    if "fuente_recaudo" not in df.columns:
        df["fuente_recaudo"] = ""
    logger.info("Pagos TW2 cargado: %d filas", len(df))
    return df
