"""
Cache local de pagos internos (PHONE / TWIST1 / TW2).

Diseno:
- Una tabla `cached_internal_payments` (Postgres local) idempotente por (source, pago_id).
- Job APScheduler diario a las 05:00 America/Bogota refresca los ultimos REFRESH_WINDOW_DAYS
  (para capturar back-dating) y purga registros mas viejos que RETENTION_DAYS.
- `fetch_internas_from_cache(desde, hasta)` reproduce el contrato de fetch_phone_tw1 /
  fetch_tw20 leyendo de la cache. Si la cache no cubre la ventana pedida, devuelve un
  flag para que el use_case haga fallback live.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, date
from typing import Optional, Tuple

import pandas as pd
from sqlalchemy import text
from sqlalchemy.orm import Session

from src.infrastructure.database import SessionLocal
from src.infrastructure.payment_reconciliation.models import (
    CachedInternalPaymentDBModel, CachedInternalPaymentsRefreshDBModel,
)
from src.infrastructure.payment_reconciliation.external_db import (
    fetch_phone_tw1, fetch_tw20, ExternalDBError,
)

logger = logging.getLogger(__name__)

# Configuracion del cache. Si en el futuro se quiere parametrizar via .env, mover a settings.
RETENTION_DAYS = 90           # registros con fecha_pago < hoy-90d se purgan
REFRESH_WINDOW_DAYS = 7       # cada corrida del job refresca los ultimos 7 dias (overlap)


# ============================================================
# UPSERT helpers
# ============================================================

def _upsert_phone_tw1(db: Session, df: pd.DataFrame) -> Tuple[int, int]:
    """Upserta el DataFrame de fetch_phone_tw1 (combinado PHONE+TWIST).
    Splittea segun la columna producto. Devuelve (rows_phone, rows_twist1)."""
    if df is None or df.empty:
        return 0, 0
    n_phone = 0
    n_tw1 = 0
    for _, row in df.iterrows():
        producto = str(row.get("producto", "PHONE")).upper()
        source = "TWIST1" if producto == "TWIST" else "PHONE"
        pago_id = str(row.get("pago_id"))
        if not pago_id or pago_id == "nan":
            continue
        fecha = row.get("fecha_recepcion")
        if pd.isna(fecha):
            continue
        fecha = pd.to_datetime(fecha).to_pydatetime().replace(tzinfo=None)
        extra = {
            "ingresado_por": row.get("ingresado_por"),
            "tipo_introduccion_pago": row.get("tipo_introduccion_pago"),
        }
        # UPSERT (Postgres: ON CONFLICT)
        db.execute(text("""
            INSERT INTO cached_internal_payments
                (source, pago_id, contrato, cus, referencia_pago, nro_documento, valor,
                 fecha_pago, tipo_pago, fuente_recaudo, estado_antes_pago, extra_json, fetched_at)
            VALUES
                (:source, :pago_id, :contrato, :cus, :referencia_pago, :nro_documento, :valor,
                 :fecha_pago, :tipo_pago, :fuente_recaudo, :estado_antes_pago, :extra_json, now())
            ON CONFLICT (source, pago_id) DO UPDATE SET
                contrato = EXCLUDED.contrato,
                cus = EXCLUDED.cus,
                referencia_pago = EXCLUDED.referencia_pago,
                nro_documento = EXCLUDED.nro_documento,
                valor = EXCLUDED.valor,
                fecha_pago = EXCLUDED.fecha_pago,
                tipo_pago = EXCLUDED.tipo_pago,
                fuente_recaudo = EXCLUDED.fuente_recaudo,
                estado_antes_pago = EXCLUDED.estado_antes_pago,
                extra_json = EXCLUDED.extra_json,
                fetched_at = now()
        """), {
            "source": source,
            "pago_id": pago_id,
            "contrato": _str_or_none(row.get("contrato")),
            "cus": _str_or_none(row.get("cus")),
            "referencia_pago": _str_or_none(row.get("referencia_pago")),
            "nro_documento": _str_or_none(row.get("nro_documento")),
            "valor": _num(row.get("valor_recibido")),
            "fecha_pago": fecha,
            "tipo_pago": _str_or_none(row.get("tipo_pago")),
            "fuente_recaudo": _str_or_none(row.get("fuente_recaudo")),
            "estado_antes_pago": _str_or_none(row.get("estado_antes_pago")),
            "extra_json": json.dumps(extra, default=str, ensure_ascii=False),
        })
        if source == "PHONE":
            n_phone += 1
        else:
            n_tw1 += 1
    db.commit()
    return n_phone, n_tw1


def _upsert_tw2(db: Session, df: pd.DataFrame) -> int:
    if df is None or df.empty:
        return 0
    n = 0
    for _, row in df.iterrows():
        pago_id = str(row.get("id_transaccion") or row.get("contrato_id"))
        if not pago_id or pago_id == "nan":
            continue
        fecha = row.get("fecha_pago")
        if pd.isna(fecha):
            continue
        fecha = pd.to_datetime(fecha).to_pydatetime().replace(tzinfo=None)
        extra = {
            "cliente_id": row.get("cliente_id"),
            "nombre": row.get("nombre"),
        }
        db.execute(text("""
            INSERT INTO cached_internal_payments
                (source, pago_id, contrato, cus, referencia_pago, nro_documento, valor,
                 fecha_pago, tipo_pago, fuente_recaudo, estado_antes_pago, extra_json, fetched_at)
            VALUES
                ('TW2', :pago_id, :contrato, :cus, :referencia_pago, :nro_documento, :valor,
                 :fecha_pago, NULL, :fuente_recaudo, NULL, :extra_json, now())
            ON CONFLICT (source, pago_id) DO UPDATE SET
                contrato = EXCLUDED.contrato,
                cus = EXCLUDED.cus,
                referencia_pago = EXCLUDED.referencia_pago,
                nro_documento = EXCLUDED.nro_documento,
                valor = EXCLUDED.valor,
                fecha_pago = EXCLUDED.fecha_pago,
                fuente_recaudo = EXCLUDED.fuente_recaudo,
                extra_json = EXCLUDED.extra_json,
                fetched_at = now()
        """), {
            "pago_id": pago_id,
            "contrato": _str_or_none(row.get("contrato_id")),
            "cus": _str_or_none(row.get("cus")),
            "referencia_pago": _str_or_none(row.get("id_transaccion")),
            "nro_documento": _str_or_none(row.get("documento")),
            "valor": _num(row.get("monto")),
            "fecha_pago": fecha,
            "fuente_recaudo": _str_or_none(row.get("fuente_recaudo")),
            "extra_json": json.dumps(extra, default=str, ensure_ascii=False),
        })
        n += 1
    db.commit()
    return n


def _str_or_none(v):
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    s = str(v).strip()
    return s if s and s.lower() != "nan" else None


def _num(v):
    try:
        if v is None or pd.isna(v):
            return 0
        return float(v)
    except (TypeError, ValueError):
        return 0


# ============================================================
# Refresh principal (idempotente)
# ============================================================

def refresh_cache(*, desde: datetime, hasta: datetime, triggered_by: str = "scheduler") -> dict:
    """Ejecuta el refresh contra MySQL alocreditprod + Postgres PDS y upsertea en cache.
    Resiliente: si una fuente falla, las demas continuan. Devuelve un dict con metricas."""
    db = SessionLocal()
    try:
        log_row = CachedInternalPaymentsRefreshDBModel(
            desde=desde, hasta=hasta, status="RUNNING", triggered_by=triggered_by,
        )
        db.add(log_row); db.commit(); db.refresh(log_row)

        n_phone = 0; n_tw1 = 0; n_tw2 = 0; n_purged = 0
        err_phone_tw1: Optional[str] = None
        err_tw2: Optional[str] = None

        # PHONE + TWIST1 desde MySQL alocreditprod
        try:
            df_phone, df_tw1 = fetch_phone_tw1(desde, hasta)
            # fetch_phone_tw1 ya splittea: re-combinamos para upsertear con el campo producto
            # (cada DF trae solo su slice; agregamos producto si no esta)
            if not df_phone.empty and "producto" not in df_phone.columns:
                df_phone = df_phone.copy(); df_phone["producto"] = "PHONE"
            if not df_tw1.empty and "producto" not in df_tw1.columns:
                df_tw1 = df_tw1.copy(); df_tw1["producto"] = "TWIST"
            combined = pd.concat([df_phone, df_tw1], ignore_index=True) if (not df_phone.empty or not df_tw1.empty) else pd.DataFrame()
            n_phone, n_tw1 = _upsert_phone_tw1(db, combined)
            logger.info("cache refresh: PHONE=%d TWIST1=%d (desde=%s hasta=%s)", n_phone, n_tw1, desde, hasta)
        except ExternalDBError as e:
            err_phone_tw1 = f"ExternalDBError: {e}"
            logger.warning("cache refresh: PHONE+TW1 fallo: %s", e)
        except Exception as e:
            err_phone_tw1 = f"{type(e).__name__}: {str(e)[:500]}"
            logger.exception("cache refresh: PHONE+TW1 error inesperado")

        # TW 2.0 desde Postgres PDS
        try:
            df_tw2 = fetch_tw20(desde.date() if isinstance(desde, datetime) else desde,
                                hasta.date() if isinstance(hasta, datetime) else hasta)
            n_tw2 = _upsert_tw2(db, df_tw2)
            logger.info("cache refresh: TW2=%d (desde=%s hasta=%s)", n_tw2, desde, hasta)
        except ExternalDBError as e:
            err_tw2 = f"ExternalDBError: {e}"
            logger.warning("cache refresh: TW2 fallo: %s", e)
        except Exception as e:
            err_tw2 = f"{type(e).__name__}: {str(e)[:500]}"
            logger.exception("cache refresh: TW2 error inesperado")

        # Purgar viejos
        try:
            cutoff = datetime.utcnow() - timedelta(days=RETENTION_DAYS)
            res = db.execute(text(
                "DELETE FROM cached_internal_payments WHERE fecha_pago < :cutoff"
            ), {"cutoff": cutoff})
            n_purged = res.rowcount or 0
            db.commit()
        except Exception as e:
            logger.warning("cache refresh: purge fallo: %s", e)

        # Status final
        if err_phone_tw1 and err_tw2:
            status = "ERROR"
        elif err_phone_tw1 or err_tw2:
            status = "PARTIAL"
        else:
            status = "OK"

        log_row.finished_at = datetime.utcnow()
        log_row.status = status
        log_row.rows_phone = n_phone
        log_row.rows_twist1 = n_tw1
        log_row.rows_tw2 = n_tw2
        log_row.rows_purged = n_purged
        log_row.error_phone_tw1 = err_phone_tw1
        log_row.error_tw2 = err_tw2
        db.commit()

        return {
            "refresh_id": log_row.id,
            "status": status,
            "rows_phone": n_phone,
            "rows_twist1": n_tw1,
            "rows_tw2": n_tw2,
            "rows_purged": n_purged,
            "error_phone_tw1": err_phone_tw1,
            "error_tw2": err_tw2,
        }
    finally:
        db.close()


def refresh_cache_default_window(triggered_by: str = "scheduler") -> dict:
    """Refresh con la ventana por defecto: ultimos REFRESH_WINDOW_DAYS desde ahora."""
    hasta = datetime.now()
    desde = hasta - timedelta(days=REFRESH_WINDOW_DAYS)
    return refresh_cache(desde=desde, hasta=hasta, triggered_by=triggered_by)


# ============================================================
# Lectura del cache (reemplaza fetch_phone_tw1 / fetch_tw20)
# ============================================================

def fetch_internas_from_cache(desde: datetime, hasta: datetime) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, bool]:
    """Devuelve (df_phone, df_tw1, df_tw2, cache_completo).
    cache_completo=True si encontramos al menos algun registro en la ventana
    (heuristica simple: si el cache tiene cualquier row dentro de [desde,hasta]).
    """
    db = SessionLocal()
    try:
        # Helper para leer un source a DataFrame con el shape que espera el motor
        def _read(source: str) -> pd.DataFrame:
            rows = db.execute(text("""
                SELECT contrato, cus, referencia_pago, nro_documento, valor,
                       fecha_pago, tipo_pago, fuente_recaudo, estado_antes_pago
                FROM cached_internal_payments
                WHERE source = :s
                  AND fecha_pago >= :desde
                  AND fecha_pago < :hasta
            """), {"s": source, "desde": desde, "hasta": hasta}).mappings().all()
            return pd.DataFrame([dict(r) for r in rows])

        df_phone = _read("PHONE")
        df_tw1 = _read("TWIST1")
        df_tw2 = _read("TW2")

        # Renombres para que el engine encuentre las columnas que espera (COLS_PHONE_TW1, COLS_TW2)
        # PHONE+TW1 espera: contrato, cus, nro_documento, valor_recibido, fecha_recepcion, tipo_pago
        for df in (df_phone, df_tw1):
            if not df.empty:
                df.rename(columns={"valor": "valor_recibido", "fecha_pago": "fecha_recepcion"}, inplace=True)
        # TW2 espera: contrato_id, cus, documento, monto, fecha_pago, fuente_recaudo
        if not df_tw2.empty:
            df_tw2.rename(columns={
                "contrato": "contrato_id", "nro_documento": "documento", "valor": "monto",
            }, inplace=True)

        cache_completo = (not df_phone.empty) or (not df_tw1.empty) or (not df_tw2.empty)
        return df_phone, df_tw1, df_tw2, cache_completo
    finally:
        db.close()


def cache_status() -> dict:
    """Resumen del estado de la cache: rango cubierto, conteos por source, edad del ultimo refresh."""
    db = SessionLocal()
    try:
        counts = db.execute(text("""
            SELECT source, COUNT(*) AS n, MIN(fecha_pago) AS desde, MAX(fecha_pago) AS hasta,
                   MAX(fetched_at) AS last_fetched
            FROM cached_internal_payments
            GROUP BY source
        """)).mappings().all()
        last_refresh = db.execute(text("""
            SELECT id, started_at, finished_at, desde, hasta, status,
                   rows_phone, rows_twist1, rows_tw2, rows_purged,
                   error_phone_tw1, error_tw2, triggered_by
            FROM cached_internal_payments_refresh
            ORDER BY started_at DESC LIMIT 1
        """)).mappings().first()
        return {
            "by_source": [dict(c) for c in counts],
            "last_refresh": dict(last_refresh) if last_refresh else None,
            "retention_days": RETENTION_DAYS,
            "refresh_window_days": REFRESH_WINDOW_DAYS,
        }
    finally:
        db.close()
