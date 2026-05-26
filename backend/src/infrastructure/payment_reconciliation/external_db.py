"""
Conectores a las BDs externas para generar las 3 bases internas:
- MySQL alocreditprod -> PHONE + TWIST 1.0 (split por columna producto en pandas)
- Postgres PDS -> TW 2.0
"""

from __future__ import annotations
import logging
import uuid as _uuid
from datetime import date, datetime
from typing import Tuple, Optional

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine


def _stringify_uuids_inplace(df: pd.DataFrame) -> None:
    """Postgres devuelve columnas UUID como objetos Python `uuid.UUID`.
    El writer de Excel (openpyxl) no sabe serializarlos y revienta. Las
    convertimos a str para que se traten como texto downstream (mismo
    comportamiento que el cache local, que las guarda como varchar)."""
    if df is None or df.empty:
        return
    for col in df.select_dtypes(include=["object"]).columns:
        series = df[col]
        # primer no-nulo
        first = series.dropna().head(1)
        if first.empty or not isinstance(first.iloc[0], _uuid.UUID):
            continue
        df[col] = series.map(lambda v: str(v) if isinstance(v, _uuid.UUID) else v)

from src.infrastructure.database import settings
from src.infrastructure.payment_reconciliation.sql_queries import SQL_PHONE_TW1, SQL_TW20

logger = logging.getLogger(__name__)


class ExternalDBError(Exception):
    """Error consultando BDs externas."""


_mysql_engine: Optional[Engine] = None
_postgres_engine: Optional[Engine] = None


def _get_mysql_engine() -> Engine:
    global _mysql_engine
    if _mysql_engine is not None:
        return _mysql_engine
    url = settings.mysql_url
    if not url:
        raise ExternalDBError("MySQL alocreditprod no esta configurado en .env")
    _mysql_engine = create_engine(url, pool_pre_ping=True, pool_recycle=3600)
    return _mysql_engine


def _get_postgres_engine() -> Engine:
    global _postgres_engine
    if _postgres_engine is not None:
        return _postgres_engine
    url = settings.postgres_pds_url
    if not url:
        raise ExternalDBError("Postgres PDS no esta configurado en .env")
    _postgres_engine = create_engine(url, pool_pre_ping=True, pool_recycle=3600)
    return _postgres_engine


def fetch_phone_tw1(fecha_inicio: datetime, fecha_fin: datetime) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """
    Consulta MySQL alocreditprod y devuelve (df_phone, df_twist1).
    El split se hace en pandas filtrando producto == 'PHONE' o 'TWIST'.
    """
    engine = _get_mysql_engine()
    with engine.connect() as conn:
        df = pd.read_sql_query(
            text(SQL_PHONE_TW1),
            conn,
            params={"fecha_inicio": fecha_inicio, "fecha_fin": fecha_fin},
        )
    logger.info("PHONE+TW1: %d filas totales", len(df))
    _stringify_uuids_inplace(df)
    if df.empty:
        cols = df.columns
        return pd.DataFrame(columns=cols), pd.DataFrame(columns=cols)
    df_phone = df[df["producto"] == "PHONE"].reset_index(drop=True)
    df_tw1 = df[df["producto"] == "TWIST"].reset_index(drop=True)
    logger.info("Split -> PHONE=%d, TWIST1=%d", len(df_phone), len(df_tw1))
    return df_phone, df_tw1


def fetch_tw20(desde: date, hasta: date) -> pd.DataFrame:
    """Consulta Postgres PDS y devuelve el DataFrame de TW 2.0."""
    engine = _get_postgres_engine()
    with engine.connect() as conn:
        df = pd.read_sql_query(
            text(SQL_TW20),
            conn,
            params={"desde": desde, "hasta": hasta},
        )
    logger.info("TW2.0: %d filas", len(df))
    _stringify_uuids_inplace(df)
    return df
