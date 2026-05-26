"""
Motor de Conciliacion de Pagos — puerto fiel del macro VBA v15.

Conventions:
- 3 bases internas (df_phone, df_tw1, df_tw2) provienen de queries SQL (DB);
  el "split" PHONE/TWIST 1.0 ya esta hecho.
- 3 corresponsales (df_pse, df_efecty, df_92380) provienen de archivos Excel.
- Las columnas se identifican por nombre (no por letra) — definidas en ColMap.

La logica de matching reproduce el VBA:
  PSE: prioridad CUS-match (col A en PSE vs col CUS en internas) y luego Key (Ced+Val+Fecha)
  EFECTY/92380: solo Key, con fallback Val+Fecha (mismo dia)

Estados emitidos: "Conciliado" / "Multiples" / "No concilia" (con prefijos emoji).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from src.domain.payment_reconciliation.entities import (
    CONCILIADO_LABEL, MULTIPLES_LABEL, NO_CONCILIA_LABEL,
    EstadoConciliacion, KPIs, NoConciliadoItem, ResumenInterna, ResumenProveedor,
)

logger = logging.getLogger(__name__)


# ============================================================
# Constantes y mapeos de columnas
# ============================================================

@dataclass(frozen=True)
class InternaCols:
    """Mapeo de columnas para una hoja interna."""
    contrato: str
    cus: str
    cedula: str
    valor: str
    fecha: str
    tipo: Optional[str] = None
    # columnas que el motor ANIADE
    key_cvf: str = "Key_CedValFecha"
    estado: str = "Conciliacion"
    proveedor: str = "Proveedor"
    valor_proveedor: str = "Valor Proveedor"
    metodo: str = "Metodo"


# Columnas reales en los archivos / DataFrames internos (basados en el macro).
# Para Pagos phone BO y Pagos twist 1, las columnas son del SQL:
#   pago_id, producto, cus, referencia_pago, nro_documento, contrato, valor_recibido,
#   tipo_pago, estado_antes_pago, fecha_recepcion, ingresado_por, fuente_recaudo, tipo_introduccion_pago
COLS_PHONE_TW1 = InternaCols(
    contrato="contrato",
    cus="cus",
    cedula="nro_documento",
    valor="valor_recibido",
    fecha="fecha_recepcion",
    tipo="tipo_pago",
)

# Para Twist 2 (Postgres PDS), las columnas son:
#   contrato_id, cus, id_transaccion, cliente_id, nombre, documento, monto, fecha_pago, fuente_recaudo
COLS_TW2 = InternaCols(
    contrato="contrato_id",
    cus="cus",
    cedula="documento",
    valor="monto",
    fecha="fecha_pago",
    tipo="fuente_recaudo",
)


@dataclass(frozen=True)
class CorresponsalCols:
    """Mapeo de columnas para un archivo corresponsal (Excel)."""
    cus: Optional[str]
    cedula: str
    valor: str
    fecha: str
    fecha_es_yyyymmdd_int: bool = False  # True solo para 92380


# PSE — columnas tipicas (alineadas con el macro: A=CUS, B=valor, F=fecha, P=cedula).
# Como vamos a recibir el archivo como Excel, lo leeremos con header y mapearemos por
# orden de columna si los nombres no estan presentes (vease excel_loader).
COLS_PSE = CorresponsalCols(cus="CUS", cedula="Cedula", valor="Valor", fecha="Fecha")
COLS_EFECTY = CorresponsalCols(cus=None, cedula="Cedula", valor="Valor", fecha="Fecha")
COLS_92380 = CorresponsalCols(cus=None, cedula="Cedula", valor="Valor", fecha="Fecha", fecha_es_yyyymmdd_int=True)


# ============================================================
# Helpers de normalizacion
# ============================================================

def _to_numeric(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce").fillna(0)


def _to_str_clean(s: pd.Series) -> pd.Series:
    """Convierte a string sin decimales para enteros, sin espacios."""
    def _clean(v):
        if pd.isna(v):
            return ""
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return str(v).strip()
    return s.map(_clean)


def _to_date_only(s: pd.Series, *, is_ddmmyyyy_int: bool = False) -> pd.Series:
    """
    Normaliza fechas a 'date' (sin hora).
    - Si is_ddmmyyyy_int (caso 92380): el campo es entero DDMMYYYY.
    """
    if is_ddmmyyyy_int:
        return s.map(_parse_ddmmyyyy_int)
    return pd.to_datetime(s, errors="coerce").dt.date


def _parse_ddmmyyyy_int(v) -> Optional[date]:
    """Convierte un entero DDMMYYYY (ej. 1052026 = 1/5/2026, 31122026 = 31/12/2026) a date."""
    if pd.isna(v):
        return None
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    if n <= 0:
        return None
    dia = n // 1_000_000
    mes = (n % 1_000_000) // 10_000
    anio = n % 10_000
    try:
        return date(year=anio, month=mes, day=dia)
    except ValueError:
        return None


def _build_key_cvf(cedula: str, valor: float, fecha_d: Optional[date]) -> Optional[str]:
    """Construye la key 'cedula|valor|YYYY-MM-DD' equivalente a cedula&"|"&valor&"|"&INT(fecha)."""
    if not cedula or fecha_d is None:
        return None
    # Valor: igualar la representacion VBA (sin decimales si es entero)
    try:
        fv = float(valor)
    except (TypeError, ValueError):
        return None
    val_str = str(int(fv)) if fv.is_integer() else f"{fv}"
    return f"{cedula}|{val_str}|{fecha_d.isoformat()}"


def _build_key_vf(valor: float, fecha_d: Optional[date]) -> Optional[str]:
    if fecha_d is None:
        return None
    try:
        fv = float(valor)
    except (TypeError, ValueError):
        return None
    val_str = str(int(fv)) if fv.is_integer() else f"{fv}"
    return f"{val_str}|{fecha_d.isoformat()}"


# ============================================================
# Motor
# ============================================================

class PaymentReconciliationEngine:
    """
    Motor de conciliacion. Mutate-in-place sobre los DataFrames que recibe.

    Uso:
        engine = PaymentReconciliationEngine(df_phone, df_tw1, df_tw2,
                                             df_pse, df_efecty, df_92380)
        engine.run()
        # ahora df_pse, df_efecty, df_92380 tienen columnas de matching
        # y df_phone/df_tw1/df_tw2 tienen columnas de conciliacion inversa
        kpis = engine.kpis(fecha_inicio, fecha_fin)
    """

    def __init__(
        self,
        df_phone: pd.DataFrame,
        df_tw1: pd.DataFrame,
        df_tw2: pd.DataFrame,
        df_pse: pd.DataFrame,
        df_efecty: pd.DataFrame,
        df_92380: pd.DataFrame,
    ):
        self.df_phone = df_phone.copy()
        self.df_tw1 = df_tw1.copy()
        self.df_tw2 = df_tw2.copy()
        self.df_pse = df_pse.copy()
        self.df_efecty = df_efecty.copy()
        self.df_92380 = df_92380.copy()

        self._normalize_types()
        self._build_internal_keys()
        # indices auxiliares: counts por key en cada interna
        self._idx: Dict[str, Dict[str, List[int]]] = {}

    # ----------------------------------------------------------
    # Step 1: normalizacion
    # ----------------------------------------------------------
    def _normalize_types(self) -> None:
        # Internas
        for df, cols in [(self.df_phone, COLS_PHONE_TW1), (self.df_tw1, COLS_PHONE_TW1), (self.df_tw2, COLS_TW2)]:
            if not df.empty:
                df[cols.cedula] = _to_str_clean(df[cols.cedula])
                df[cols.cus] = _to_str_clean(df[cols.cus])
                df[cols.valor] = _to_numeric(df[cols.valor])
                df["_fecha_d"] = _to_date_only(df[cols.fecha])

        # PSE
        if not self.df_pse.empty:
            self.df_pse[COLS_PSE.cedula] = _to_str_clean(self.df_pse[COLS_PSE.cedula])
            self.df_pse[COLS_PSE.cus] = _to_str_clean(self.df_pse[COLS_PSE.cus])
            self.df_pse[COLS_PSE.valor] = _to_numeric(self.df_pse[COLS_PSE.valor])
            self.df_pse["_fecha_d"] = _to_date_only(self.df_pse[COLS_PSE.fecha])

        # EFECTY
        if not self.df_efecty.empty:
            self.df_efecty[COLS_EFECTY.cedula] = _to_str_clean(self.df_efecty[COLS_EFECTY.cedula])
            self.df_efecty[COLS_EFECTY.valor] = _to_numeric(self.df_efecty[COLS_EFECTY.valor])
            self.df_efecty["_fecha_d"] = _to_date_only(self.df_efecty[COLS_EFECTY.fecha])

        # 92380 (fecha en DDMMYYYY entero)
        if not self.df_92380.empty:
            self.df_92380[COLS_92380.cedula] = _to_str_clean(self.df_92380[COLS_92380.cedula])
            self.df_92380[COLS_92380.valor] = _to_numeric(self.df_92380[COLS_92380.valor])
            self.df_92380["_fecha_d"] = _to_date_only(self.df_92380[COLS_92380.fecha], is_ddmmyyyy_int=True)

    def _build_internal_keys(self) -> None:
        """Construye Key_CedValFecha en cada interna."""
        for df, cols in [(self.df_phone, COLS_PHONE_TW1), (self.df_tw1, COLS_PHONE_TW1), (self.df_tw2, COLS_TW2)]:
            if df.empty:
                df[cols.key_cvf] = pd.Series(dtype=object)
                continue
            df[cols.key_cvf] = [
                _build_key_cvf(ced, val, fd)
                for ced, val, fd in zip(df[cols.cedula], df[cols.valor], df["_fecha_d"])
            ]

    def _build_idx(self, df: pd.DataFrame, cols: InternaCols, key_name: str) -> None:
        """Indexa Key -> list of row indices para conteos rapidos."""
        idx: Dict[str, List[int]] = {}
        if not df.empty and cols.key_cvf in df.columns:
            for i, k in enumerate(df[cols.key_cvf]):
                if k:
                    idx.setdefault(k, []).append(i)
        self._idx[key_name] = idx

    def _count_in(self, key: Optional[str], idx_name: str) -> int:
        if not key:
            return 0
        return len(self._idx.get(idx_name, {}).get(key, []))

    def _first_match(self, key: Optional[str], idx_name: str, df: pd.DataFrame, col: str) -> str:
        if not key:
            return ""
        idxs = self._idx.get(idx_name, {}).get(key, [])
        if not idxs:
            return ""
        return str(df[col].iloc[idxs[0]])

    # ----------------------------------------------------------
    # Conciliacion PSE (con CUS)
    # ----------------------------------------------------------
    def conciliar_pse(self) -> None:
        df = self.df_pse
        if df.empty:
            return

        # Construir indices Key_CVF de cada interna
        self._build_idx(self.df_phone, COLS_PHONE_TW1, "ph_kcvf")
        self._build_idx(self.df_tw1, COLS_PHONE_TW1, "t1_kcvf")
        self._build_idx(self.df_tw2, COLS_TW2, "t2_kcvf")
        # Indices CUS -> row index para cada interna
        idx_ph_cus = self._index_by_col(self.df_phone, COLS_PHONE_TW1.cus)
        idx_t1_cus = self._index_by_col(self.df_tw1, COLS_PHONE_TW1.cus)
        idx_t2_cus = self._index_by_col(self.df_tw2, COLS_TW2.cus)

        # Key PSE (cedula | valor | fecha)
        df["Key_CedValFecha"] = [
            _build_key_cvf(c, v, f)
            for c, v, f in zip(df[COLS_PSE.cedula], df[COLS_PSE.valor], df["_fecha_d"])
        ]

        m_phone_cus, m_tw1_cus, m_tw2_cus = [], [], []
        m_phone_key, m_tw1_key, m_tw2_key = [], [], []
        cnt_ph, cnt_t1, cnt_t2, cnt_total = [], [], [], []
        estado, fuente_match, contrato_recup, metodo = [], [], [], []

        for cus, key in zip(df[COLS_PSE.cus], df["Key_CedValFecha"]):
            # Match por CUS
            ph_cus = self._lookup(idx_ph_cus, cus, self.df_phone, COLS_PHONE_TW1.contrato)
            t1_cus = self._lookup(idx_t1_cus, cus, self.df_tw1, COLS_PHONE_TW1.contrato)
            t2_cus = self._lookup(idx_t2_cus, cus, self.df_tw2, COLS_TW2.contrato)
            m_phone_cus.append(ph_cus)
            m_tw1_cus.append(t1_cus)
            m_tw2_cus.append(t2_cus)

            cph = self._count_in(key, "ph_kcvf")
            ct1 = self._count_in(key, "t1_kcvf")
            ct2 = self._count_in(key, "t2_kcvf")
            tot = cph + ct1 + ct2
            cnt_ph.append(cph)
            cnt_t1.append(ct1)
            cnt_t2.append(ct2)
            cnt_total.append(tot)

            # M_*_Key SOLO si no hubo match por CUS previo (replica del macro)
            m_phone_key.append("" if ph_cus else self._first_match(key, "ph_kcvf", self.df_phone, COLS_PHONE_TW1.contrato))
            m_tw1_key.append(
                "" if (ph_cus or t1_cus)
                else self._first_match(key, "t1_kcvf", self.df_tw1, COLS_PHONE_TW1.contrato)
            )
            m_tw2_key.append(
                "" if (ph_cus or t1_cus or t2_cus)
                else self._first_match(key, "t2_kcvf", self.df_tw2, COLS_TW2.contrato)
            )

            # Estado final
            if ph_cus or t1_cus or t2_cus:
                estado.append(CONCILIADO_LABEL)
            elif tot == 1:
                estado.append(CONCILIADO_LABEL)
            elif tot > 1:
                estado.append(MULTIPLES_LABEL)
            else:
                estado.append(NO_CONCILIA_LABEL)

            # Fuente del match
            if ph_cus:
                fuente_match.append("PHONNE")
                contrato_recup.append(ph_cus)
                metodo.append("CUS")
            elif t1_cus:
                fuente_match.append("TWIST1")
                contrato_recup.append(t1_cus)
                metodo.append("CUS")
            elif t2_cus:
                fuente_match.append("TW2")
                contrato_recup.append(t2_cus)
                metodo.append("CUS")
            elif tot == 1:
                if cph == 1:
                    fuente_match.append("PHONNE")
                    contrato_recup.append(self._first_match(key, "ph_kcvf", self.df_phone, COLS_PHONE_TW1.contrato))
                elif ct1 == 1:
                    fuente_match.append("TWIST1")
                    contrato_recup.append(self._first_match(key, "t1_kcvf", self.df_tw1, COLS_PHONE_TW1.contrato))
                else:
                    fuente_match.append("TW2")
                    contrato_recup.append(self._first_match(key, "t2_kcvf", self.df_tw2, COLS_TW2.contrato))
                metodo.append("Ced+Val+Fecha")
            elif tot > 1:
                fuente_match.append("AMBIGUO")
                contrato_recup.append("")
                metodo.append("Ambiguo")
            else:
                fuente_match.append("SIN MATCH")
                contrato_recup.append("")
                metodo.append("-")

        df["M_PHONNE_CUS"] = m_phone_cus
        df["M_TW1_CUS"] = m_tw1_cus
        df["M_TW2_CUS"] = m_tw2_cus
        df["M_PHONNE_Key"] = m_phone_key
        df["M_TW1_Key"] = m_tw1_key
        df["M_TW2_Key"] = m_tw2_key
        df["Cnt_PHONNE"] = cnt_ph
        df["Cnt_TW1"] = cnt_t1
        df["Cnt_TW2"] = cnt_t2
        df["Cnt_Total"] = cnt_total
        df["Estado_Final"] = estado
        df["Fuente_Match"] = fuente_match
        df["Contrato_Recup"] = contrato_recup
        df["Metodo_Match"] = metodo

    @staticmethod
    def _index_by_col(df: pd.DataFrame, col: str) -> Dict[str, List[int]]:
        idx: Dict[str, List[int]] = {}
        if df.empty or col not in df.columns:
            return idx
        for i, v in enumerate(df[col]):
            s = str(v).strip() if v is not None else ""
            if s and s.lower() != "nan":
                idx.setdefault(s, []).append(i)
        return idx

    @staticmethod
    def _lookup(idx: Dict[str, List[int]], key, df: pd.DataFrame, col: str) -> str:
        if not key:
            return ""
        k = str(key).strip()
        if not k or k.lower() == "nan":
            return ""
        rows = idx.get(k)
        if not rows:
            return ""
        return str(df[col].iloc[rows[0]])

    # ----------------------------------------------------------
    # Conciliacion EFECTY / 92380 (sin CUS)
    # ----------------------------------------------------------
    def conciliar_sin_cus(self, fuente: str) -> None:
        if fuente == "EFECTY":
            df = self.df_efecty
            cols = COLS_EFECTY
        elif fuente == "92380":
            df = self.df_92380
            cols = COLS_92380
        else:
            raise ValueError(fuente)
        if df.empty:
            return

        # Asegurar indices internos
        if "ph_kcvf" not in self._idx:
            self._build_idx(self.df_phone, COLS_PHONE_TW1, "ph_kcvf")
            self._build_idx(self.df_tw1, COLS_PHONE_TW1, "t1_kcvf")
            self._build_idx(self.df_tw2, COLS_TW2, "t2_kcvf")

        # Indices Val+Fecha (fallback)
        idx_ph_vf = self._index_val_fecha(self.df_phone, COLS_PHONE_TW1)
        idx_t1_vf = self._index_val_fecha(self.df_tw1, COLS_PHONE_TW1)
        idx_t2_vf = self._index_val_fecha(self.df_tw2, COLS_TW2)

        df["Key_CedValFecha"] = [
            _build_key_cvf(c, v, f)
            for c, v, f in zip(df[cols.cedula], df[cols.valor], df["_fecha_d"])
        ]
        df["Key2_ValFecha"] = [
            _build_key_vf(v, f)
            for v, f in zip(df[cols.valor], df["_fecha_d"])
        ]

        cnt_ph_cvf, cnt_t1_cvf, cnt_t2_cvf, total_cvf = [], [], [], []
        cnt_ph_vf, cnt_t1_vf, cnt_t2_vf, total_vf = [], [], [], []
        estado, fuente_match, contrato_recup, metodo = [], [], [], []

        for key_cvf, key_vf in zip(df["Key_CedValFecha"], df["Key2_ValFecha"]):
            c_ph_cvf = self._count_in(key_cvf, "ph_kcvf")
            c_t1_cvf = self._count_in(key_cvf, "t1_kcvf")
            c_t2_cvf = self._count_in(key_cvf, "t2_kcvf")
            t_cvf = c_ph_cvf + c_t1_cvf + c_t2_cvf
            cnt_ph_cvf.append(c_ph_cvf)
            cnt_t1_cvf.append(c_t1_cvf)
            cnt_t2_cvf.append(c_t2_cvf)
            total_cvf.append(t_cvf)

            c_ph_vf = len(idx_ph_vf.get(key_vf, [])) if key_vf else 0
            c_t1_vf = len(idx_t1_vf.get(key_vf, [])) if key_vf else 0
            c_t2_vf = len(idx_t2_vf.get(key_vf, [])) if key_vf else 0
            t_vf = c_ph_vf + c_t1_vf + c_t2_vf
            cnt_ph_vf.append(c_ph_vf)
            cnt_t1_vf.append(c_t1_vf)
            cnt_t2_vf.append(c_t2_vf)
            total_vf.append(t_vf)

            # Estado
            if t_cvf == 1:
                estado.append(CONCILIADO_LABEL)
                if c_ph_cvf == 1:
                    fm, cr = "PHONNE", self._first_match(key_cvf, "ph_kcvf", self.df_phone, COLS_PHONE_TW1.contrato)
                elif c_t1_cvf == 1:
                    fm, cr = "TWIST1", self._first_match(key_cvf, "t1_kcvf", self.df_tw1, COLS_PHONE_TW1.contrato)
                else:
                    fm, cr = "TW2", self._first_match(key_cvf, "t2_kcvf", self.df_tw2, COLS_TW2.contrato)
                fuente_match.append(fm)
                contrato_recup.append(cr)
                metodo.append("Ced+Val+Fecha")
            elif t_cvf > 1:
                estado.append(MULTIPLES_LABEL)
                fuente_match.append("AMBIGUO")
                contrato_recup.append("")
                metodo.append("Ambiguo CVF")
            elif t_vf == 1:
                estado.append(CONCILIADO_LABEL)
                if c_ph_vf == 1:
                    fm = "PHONNE"
                elif c_t1_vf == 1:
                    fm = "TWIST1"
                else:
                    fm = "TW2"
                fuente_match.append(fm)
                contrato_recup.append("(rec V+F)")
                metodo.append("Val+Fecha")
            elif t_vf > 1:
                estado.append(MULTIPLES_LABEL)
                fuente_match.append("AMBIGUO")
                contrato_recup.append("")
                metodo.append("Ambiguo VF")
            else:
                estado.append(NO_CONCILIA_LABEL)
                fuente_match.append("SIN MATCH")
                contrato_recup.append("")
                metodo.append("-")

        df["Cnt_PH_CVF"] = cnt_ph_cvf
        df["Cnt_T1_CVF"] = cnt_t1_cvf
        df["Cnt_T2_CVF"] = cnt_t2_cvf
        df["Total_CVF"] = total_cvf
        df["Cnt_PH_VF"] = cnt_ph_vf
        df["Cnt_T1_VF"] = cnt_t1_vf
        df["Cnt_T2_VF"] = cnt_t2_vf
        df["Total_VF"] = total_vf
        df["Estado_Final"] = estado
        df["Fuente_Match"] = fuente_match
        df["Contrato_Recup"] = contrato_recup
        df["Metodo_Match"] = metodo

    @staticmethod
    def _index_val_fecha(df: pd.DataFrame, cols: InternaCols) -> Dict[str, List[int]]:
        idx: Dict[str, List[int]] = {}
        if df.empty:
            return idx
        for i, (v, f) in enumerate(zip(df[cols.valor], df["_fecha_d"])):
            k = _build_key_vf(v, f)
            if k:
                idx.setdefault(k, []).append(i)
        return idx

    # ----------------------------------------------------------
    # Conciliacion inversa (internas -> corresponsales)
    # ----------------------------------------------------------
    def llenar_conciliacion_inversa(self) -> None:
        self._build_idx_corresponsal()  # Key_CVF en PSE/EFECTY/92380

        for df, cols in [
            (self.df_phone, COLS_PHONE_TW1),
            (self.df_tw1, COLS_PHONE_TW1),
            (self.df_tw2, COLS_TW2),
        ]:
            if df.empty:
                df[cols.estado] = []
                df[cols.proveedor] = []
                df[cols.valor_proveedor] = []
                df[cols.metodo] = []
                continue
            estados, provs, val_provs, metodos = [], [], [], []
            for cus, ced, val, fecha, key_cvf in zip(
                df[cols.cus], df[cols.cedula], df[cols.valor],
                df["_fecha_d"], df[cols.key_cvf]
            ):
                # 1) ¿PSE-CUS? (CUS de PSE coincide con CUS de la interna Y el valor coincide)
                #    Comparación monetaria con Decimal a 2 decimales (precisión COP)
                #    en lugar de tolerancia float arbitraria que generaba falsos matches.
                pse_cus_rows = self._idx_pse_cus.get(str(cus).strip(), []) if cus else []
                pse_cus_match_val = None
                try:
                    from decimal import Decimal, ROUND_HALF_UP
                    val_q = Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                except Exception:
                    val_q = None
                for ri in pse_cus_rows:
                    pse_raw = self.df_pse[COLS_PSE.valor].iloc[ri]
                    try:
                        from decimal import Decimal, ROUND_HALF_UP
                        pse_q = Decimal(str(pse_raw)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    except Exception:
                        pse_q = None
                    if val_q is not None and pse_q is not None and pse_q == val_q:
                        pse_cus_match_val = float(pse_raw)
                        break

                cnt_pse = len(self._idx_pse_kcvf.get(key_cvf, [])) if key_cvf else 0
                cnt_efec = len(self._idx_efecty_kcvf.get(key_cvf, [])) if key_cvf else 0
                cnt_9 = len(self._idx_92380_kcvf.get(key_cvf, [])) if key_cvf else 0
                total = cnt_pse + cnt_efec + cnt_9

                # IMPORTANTE: la prioridad replica el IF anidado del macro:
                #   IF(COUNTIF(PSE!AG,k)=1,"PSE",
                #     IF(COUNTIF(EFECTY!U,k)=1,"EFECTY",
                #       IF(COUNTIF('92380'!J,k)=1,"92380",
                #         IF(suma>1,"AMBIGUO","SIN MATCH"))))
                # Es decir: la primera fuente con count=1 GANA, sin importar las demas.
                if pse_cus_match_val is not None:
                    proveedor = "PSE-CUS"
                    estado = CONCILIADO_LABEL
                    val_prov = pse_cus_match_val
                    met = "CUS"
                elif cnt_pse == 1:
                    proveedor = "PSE"
                    estado = CONCILIADO_LABEL
                    ri = self._idx_pse_kcvf[key_cvf][0]
                    val_prov = float(self.df_pse[COLS_PSE.valor].iloc[ri])
                    met = "Ced+Val+Fecha"
                elif cnt_efec == 1:
                    proveedor = "EFECTY"
                    estado = CONCILIADO_LABEL
                    ri = self._idx_efecty_kcvf[key_cvf][0]
                    val_prov = float(self.df_efecty[COLS_EFECTY.valor].iloc[ri])
                    met = "Ced+Val+Fecha"
                elif cnt_9 == 1:
                    proveedor = "92380"
                    estado = CONCILIADO_LABEL
                    ri = self._idx_92380_kcvf[key_cvf][0]
                    val_prov = float(self.df_92380[COLS_92380.valor].iloc[ri])
                    met = "Ced+Val+Fecha"
                elif total > 1:
                    proveedor = "AMBIGUO"
                    estado = MULTIPLES_LABEL
                    val_prov = ""
                    met = "-"
                else:
                    proveedor = "SIN MATCH"
                    estado = NO_CONCILIA_LABEL
                    val_prov = ""
                    met = "-"

                estados.append(estado)
                provs.append(proveedor)
                val_provs.append(val_prov)
                metodos.append(met)
            df[cols.estado] = estados
            df[cols.proveedor] = provs
            df[cols.valor_proveedor] = val_provs
            df[cols.metodo] = metodos

    def _build_idx_corresponsal(self) -> None:
        # Key_CVF en cada corresponsal
        def kcvf_index(df: pd.DataFrame, cols: CorresponsalCols) -> Dict[str, List[int]]:
            idx: Dict[str, List[int]] = {}
            if df.empty or "Key_CedValFecha" not in df.columns:
                return idx
            for i, k in enumerate(df["Key_CedValFecha"]):
                if k:
                    idx.setdefault(k, []).append(i)
            return idx

        self._idx_pse_kcvf = kcvf_index(self.df_pse, COLS_PSE)
        self._idx_efecty_kcvf = kcvf_index(self.df_efecty, COLS_EFECTY)
        self._idx_92380_kcvf = kcvf_index(self.df_92380, COLS_92380)
        self._idx_pse_cus = self._index_by_col(self.df_pse, COLS_PSE.cus) if not self.df_pse.empty else {}

    # ----------------------------------------------------------
    # Orquestador
    # ----------------------------------------------------------
    def run(self) -> float:
        t0 = time.perf_counter()
        self.conciliar_pse()
        self.conciliar_sin_cus("EFECTY")
        self.conciliar_sin_cus("92380")
        self.llenar_conciliacion_inversa()
        elapsed = time.perf_counter() - t0
        logger.info("Conciliacion completada en %.2fs", elapsed)
        return elapsed

    # ----------------------------------------------------------
    # KPIs y diagnostico
    # ----------------------------------------------------------
    def _resumen_corresponsal(self, df: pd.DataFrame, valor_col: str, estado_col: str = "Estado_Final") -> ResumenProveedor:
        if df.empty or estado_col not in df.columns:
            return ResumenProveedor(
                proveedor="", total=0, conciliados=0, multiples=0, no_concilia=0,
                pct_conciliado=0.0, valor_total=0.0, valor_conciliado=0.0,
                valor_multiples=0.0, valor_no_concilia=0.0,
            )
        is_con = df[estado_col].astype(str).str.contains("Conciliado", na=False)
        is_mul = df[estado_col].astype(str).str.contains("Multiples", na=False)
        is_no = df[estado_col].astype(str).str.contains("No concilia", na=False)
        total = len(df)
        c, m, n = int(is_con.sum()), int(is_mul.sum()), int(is_no.sum())
        vt = float(df[valor_col].sum())
        vc = float(df.loc[is_con, valor_col].sum())
        vm = float(df.loc[is_mul, valor_col].sum())
        vn = float(df.loc[is_no, valor_col].sum())
        return ResumenProveedor(
            proveedor="", total=total, conciliados=c, multiples=m, no_concilia=n,
            pct_conciliado=(c / total) if total else 0.0,
            valor_total=vt, valor_conciliado=vc, valor_multiples=vm, valor_no_concilia=vn,
        )

    def _resumen_interna(self, df: pd.DataFrame, valor_col: str, estado_col: str) -> ResumenInterna:
        if df.empty or estado_col not in df.columns:
            return ResumenInterna(base="", valor_total=0.0, valor_conciliado=0.0,
                                  valor_multiples=0.0, valor_no_concilia=0.0, pct_conciliado=0.0)
        is_con = df[estado_col].astype(str).str.contains("Conciliado", na=False)
        is_mul = df[estado_col].astype(str).str.contains("Multiples", na=False)
        is_no = df[estado_col].astype(str).str.contains("No concilia", na=False)
        vt = float(df[valor_col].sum())
        vc = float(df.loc[is_con, valor_col].sum())
        vm = float(df.loc[is_mul, valor_col].sum())
        vn = float(df.loc[is_no, valor_col].sum())
        return ResumenInterna(
            base="", valor_total=vt, valor_conciliado=vc, valor_multiples=vm,
            valor_no_concilia=vn, pct_conciliado=(vc / vt) if vt else 0.0,
        )

    def kpis(self, fecha_inicio: datetime, fecha_fin: datetime, duracion: float = 0.0) -> KPIs:
        proveedores: List[ResumenProveedor] = []
        for name, df, vcol in [
            ("PSE", self.df_pse, COLS_PSE.valor),
            ("EFECTY", self.df_efecty, COLS_EFECTY.valor),
            ("92380", self.df_92380, COLS_92380.valor),
        ]:
            r = self._resumen_corresponsal(df, vcol)
            r.proveedor = name
            proveedores.append(r)

        internas: List[ResumenInterna] = []
        for name, df, vcol, ecol in [
            ("Pagos phone BO", self.df_phone, COLS_PHONE_TW1.valor, COLS_PHONE_TW1.estado),
            ("Pagos twist 1", self.df_tw1, COLS_PHONE_TW1.valor, COLS_PHONE_TW1.estado),
            ("Pagos Twist 2 BO", self.df_tw2, COLS_TW2.valor, COLS_TW2.estado),
        ]:
            r = self._resumen_interna(df, vcol, ecol)
            r.base = name
            internas.append(r)

        total_corr = sum(p.valor_total for p in proveedores)
        total_int = sum(i.valor_total for i in internas)
        return KPIs(
            fecha_inicio=fecha_inicio,
            fecha_fin=fecha_fin,
            proveedores=proveedores,
            internas=internas,
            no_conciliados=self.generar_no_conciliados(),
            diferencia_internas_vs_corresponsales=total_int - total_corr,
            duracion_segundos=duracion,
        )

    # ----------------------------------------------------------
    # No conciliados (con diagnostico)
    # ----------------------------------------------------------
    def generar_no_conciliados(self) -> List[NoConciliadoItem]:
        out: List[NoConciliadoItem] = []

        def _no_con(df, cols_or_corr, origen, fuente_recaudo, diag, accion, has_cus=False):
            if df.empty or "Estado_Final" not in df.columns:
                return
            for i, row in df.iterrows():
                if "No concilia" not in str(row["Estado_Final"]):
                    continue
                out.append(NoConciliadoItem(
                    origen=origen,
                    fila=int(i) + 2,
                    cus=str(row[cols_or_corr.cus]) if has_cus and cols_or_corr.cus else None,
                    cedula=str(row[cols_or_corr.cedula]),
                    valor=float(row[cols_or_corr.valor]),
                    fecha=str(row["_fecha_d"]),
                    fuente_recaudo=fuente_recaudo,
                    diagnostico=diag,
                    accion=accion,
                ))

        _no_con(self.df_pse, COLS_PSE, "PSE (corresponsal)", "PSE",
                "Pago PSE aprobado sin contrato interno",
                "URGENTE: Investigar - pago real sin registro interno", has_cus=True)
        _no_con(self.df_efecty, COLS_EFECTY, "EFECTY (corresponsal)", "EFECTY",
                "Pago EFECTY sin contrato interno",
                "Investigar: pago EFECTY sin registro interno")
        _no_con(self.df_92380, COLS_92380, "92380 (corresponsal)", "BANCOLOMBIA A LA MANO",
                "Pago 92380 sin contrato interno",
                "Investigar: pago Bancolombia sin registro")

        # Ambiguos 92380 con diagnostico cruzado
        if not self.df_92380.empty and "Estado_Final" in self.df_92380.columns:
            for i, row in self.df_92380.iterrows():
                est = str(row["Estado_Final"])
                if "Multiples" not in est or "Conciliado" in est:
                    continue
                ced = str(row[COLS_92380.cedula])
                val = float(row[COLS_92380.valor])
                ph_ctos = self._contratos_de(self.df_phone, COLS_PHONE_TW1, ced, val)
                t2_ctos = self._contratos_de(self.df_tw2, COLS_TW2, ced, val)
                if ph_ctos and t2_ctos:
                    diag = f"Multiples: PHONNE [{', '.join(ph_ctos)}] vs TW2 [{', '.join(t2_ctos)}]"
                    accion = "Asignar manualmente: cliente tiene contrato en PHONNE y TW2"
                elif ph_ctos:
                    diag = f"Multiples: contrato {', '.join(ph_ctos)} duplicado en PHONNE"
                    accion = "Revisar: mismo contrato registrado 2 veces. Posible doble carga"
                elif t2_ctos:
                    diag = f"Multiples: contrato {', '.join(t2_ctos)} duplicado en TW2"
                    accion = "Revisar: mismo contrato registrado 2 veces. Posible doble carga"
                else:
                    diag = "Multiples: candidatos no identificados"
                    accion = "Revisar manualmente"
                out.append(NoConciliadoItem(
                    origen="92380 (corresponsal)",
                    fila=int(i) + 1, cus=None, cedula=ced, valor=val,
                    fecha=str(row["_fecha_d"]),
                    fuente_recaudo="BANCOLOMBIA A LA MANO",
                    diagnostico=diag, accion=accion,
                ))

        # No conciliados internos (no encontrados en corresponsales)
        for df, cols, origen in [
            (self.df_phone, COLS_PHONE_TW1, "Pagos phone BO (interna)"),
            (self.df_tw1, COLS_PHONE_TW1, "Pagos twist 1 (interna)"),
            (self.df_tw2, COLS_TW2, "Pagos TW2 BO (interna)"),
        ]:
            if df.empty or cols.estado not in df.columns:
                continue
            for i, row in df.iterrows():
                if "No concilia" not in str(row[cols.estado]):
                    continue
                fr = str(row[cols.tipo]) if cols.tipo and cols.tipo in row else ""
                out.append(NoConciliadoItem(
                    origen=origen,
                    fila=int(i) + 2,
                    cus=str(row[cols.cus]) if cols.cus in row else None,
                    cedula=str(row[cols.cedula]),
                    valor=float(row[cols.valor]),
                    fecha=str(row["_fecha_d"]),
                    fuente_recaudo=fr,
                    diagnostico=f"Interno sin corresponsal: {fr}",
                    accion=_accion_sin_corresponsal(fr),
                ))
        return out

    @staticmethod
    def _contratos_de(df: pd.DataFrame, cols: InternaCols, cedula: str, valor: float) -> List[str]:
        if df.empty:
            return []
        match = df[(df[cols.cedula] == cedula) & (np.isclose(df[cols.valor], valor))]
        return [str(c) for c in match[cols.contrato].tolist()]


def _accion_sin_corresponsal(fuente: str) -> str:
    f = (fuente or "").strip().upper()
    if "PUNTORED" in f:
        return "Solicitar archivo PuntoRed para conciliar"
    if "EFECTY" in f:
        return "Revisar: pago EFECTY sin corresponsal cruzado"
    return f"Revisar manualmente - fuente: {fuente}"
