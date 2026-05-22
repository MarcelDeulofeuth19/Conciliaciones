"""
Derivacion del periodo (fecha_inicio, fecha_fin) a partir de los 3 archivos
corresponsales que sube el usuario.

Reglas:
- fecha_inicio = MIN(min(PSE.Fecha), min(EFECTY.Fecha), min(92380.Fecha))
  normalizado a inicio del dia (00:00:00).
- fecha_fin = MAX(...) normalizado a INICIO DEL DIA SIGUIENTE (00:00:00),
  porque las queries SQL usan '< :fecha_fin' (exclusivo) y queremos
  cubrir TODO el ultimo dia inclusive.
- 92380 trae fecha en formato entero DDMMYYYY -> usa _parse_ddmmyyyy_int.
- Si no se puede derivar (todos los archivos vacios o fechas ilegibles),
  levanta PeriodDerivationError.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Optional

import pandas as pd

from src.application.payment_reconciliation.engine import _parse_ddmmyyyy_int


class PeriodDerivationError(Exception):
    """No se pudo derivar el periodo de los archivos corresponsales."""


def _series_to_dates(s: pd.Series, *, is_ddmmyyyy_int: bool) -> pd.Series:
    if is_ddmmyyyy_int:
        return s.map(_parse_ddmmyyyy_int).dropna()
    parsed = pd.to_datetime(s, errors="coerce").dropna()
    return parsed.dt.date


def _safe_minmax(s: pd.Series, *, is_ddmmyyyy_int: bool = False) -> tuple[Optional[date], Optional[date]]:
    if s is None or len(s) == 0:
        return None, None
    dates = _series_to_dates(s, is_ddmmyyyy_int=is_ddmmyyyy_int)
    if dates.empty:
        return None, None
    return min(dates), max(dates)


def derive_period(
    *,
    df_pse: pd.DataFrame,
    df_efecty: pd.DataFrame,
    df_92380: pd.DataFrame,
) -> tuple[datetime, datetime]:
    """
    Devuelve (fecha_inicio, fecha_fin) como datetime aware-naive en UTC-local.

    - fecha_inicio: 00:00:00 del dia min
    - fecha_fin:    00:00:00 del dia (max + 1) -> queries con '<' cubren todo el max
    """
    candidates: list[tuple[Optional[date], Optional[date]]] = []

    if df_pse is not None and not df_pse.empty and "Fecha" in df_pse.columns:
        candidates.append(_safe_minmax(df_pse["Fecha"]))
    if df_efecty is not None and not df_efecty.empty and "Fecha" in df_efecty.columns:
        candidates.append(_safe_minmax(df_efecty["Fecha"]))
    if df_92380 is not None and not df_92380.empty and "Fecha" in df_92380.columns:
        candidates.append(_safe_minmax(df_92380["Fecha"], is_ddmmyyyy_int=True))

    mins = [c[0] for c in candidates if c[0] is not None]
    maxs = [c[1] for c in candidates if c[1] is not None]
    if not mins or not maxs:
        raise PeriodDerivationError(
            "No se pudieron leer fechas validas en ninguno de los 3 archivos corresponsales. "
            "Revisa los encabezados / formato de columnas Fecha."
        )

    fmin = min(mins)
    fmax = max(maxs)
    if fmax < fmin:
        raise PeriodDerivationError("Rango invalido: max < min")

    fecha_inicio = datetime(fmin.year, fmin.month, fmin.day, 0, 0, 0)
    fecha_fin = datetime(fmax.year, fmax.month, fmax.day, 0, 0, 0) + timedelta(days=1)
    return fecha_inicio, fecha_fin
