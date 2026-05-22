"""
Casos de uso del modulo de Conciliacion de Pagos.
Orquesta: ingesta -> motor -> persistencia -> generacion Excel -> notificacion.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from datetime import datetime
from typing import List, Optional

from src.application.payment_reconciliation.engine import (
    PaymentReconciliationEngine, COLS_PHONE_TW1, COLS_TW2, COLS_PSE, COLS_EFECTY, COLS_92380,
)
from src.domain.payment_reconciliation.entities import KPIs, NoConciliadoItem
from src.infrastructure.payment_reconciliation.external_db import fetch_phone_tw1, fetch_tw20, ExternalDBError
from src.infrastructure.payment_reconciliation.excel_loader import load_pse, load_efecty, load_92380
from src.infrastructure.payment_reconciliation.excel_writer import build_workbook
from src.infrastructure.payment_reconciliation.models import (
    PaymentReconciliationRunDBModel, PaymentReconciliationItemDBModel,
)
from src.infrastructure.payment_reconciliation.repository import PaymentReconciliationRunRepository
from src.infrastructure.payment_reconciliation.smtp_notifier import send_run_summary, build_summary_html
from src.application.audit_service import AuditService
from src.infrastructure.auth.audit_events import AuditEvent
from src.infrastructure.auth.repository import UserRepository

logger = logging.getLogger(__name__)


class RunPaymentReconciliationUseCase:
    """
    Ejecuta una corrida completa de conciliacion de pagos.
    Diseno SINCRONO: el endpoint lo dispara en background task.
    """
    def __init__(self, runs: PaymentReconciliationRunRepository, audit: Optional[AuditService] = None):
        self.runs = runs
        self.audit = audit

    def _audit_actor(self, run: PaymentReconciliationRunDBModel):
        """Recupera el UserDBModel para el actor del run (puede ser None)."""
        if not run.user_id:
            return None
        try:
            return UserRepository(self.runs.db).get_by_id(run.user_id)
        except Exception:
            return None

    def execute(
        self,
        *,
        run: PaymentReconciliationRunDBModel,
        pse_path: str,
        efecty_path: str,
        nine_path: str,
        notify_email_to: Optional[List[str]] = None,
        input_hash: Optional[str] = None,
    ) -> KPIs:
        run.status = "RUNNING"
        if input_hash and not run.input_hash:
            run.input_hash = input_hash
        self.runs.update(run)

        actor = self._audit_actor(run)
        if self.audit:
            self.audit.log(
                AuditEvent.PAYMENTS_RUN_STARTED, actor=actor,
                resource="payments_run", resource_id=str(run.id),
            )

        warnings: List[str] = []
        try:
            # 1) Ingesta de bases internas (resiliente: si una BD falla, sigue con vacio)
            import pandas as _pd
            try:
                logger.info("Run %d: consultando MySQL alocreditprod...", run.id)
                df_phone, df_tw1 = fetch_phone_tw1(run.fecha_inicio, run.fecha_fin)
            except ExternalDBError as e:
                logger.warning("Run %d: MySQL alocreditprod no disponible: %s", run.id, e)
                warnings.append(f"PHONE+TWIST 1.0 vacios — MySQL alocreditprod no disponible: {e}")
                df_phone = _pd.DataFrame()
                df_tw1 = _pd.DataFrame()
            except Exception as e:
                logger.warning("Run %d: fallo MySQL alocreditprod: %s", run.id, e)
                warnings.append(f"PHONE+TWIST 1.0 vacios — error al consultar MySQL: {type(e).__name__}: {str(e)[:200]}")
                df_phone = _pd.DataFrame()
                df_tw1 = _pd.DataFrame()

            try:
                logger.info("Run %d: consultando Postgres PDS...", run.id)
                df_tw2 = fetch_tw20(run.fecha_inicio.date(), run.fecha_fin.date())
            except ExternalDBError as e:
                logger.warning("Run %d: Postgres PDS no disponible: %s", run.id, e)
                warnings.append(f"TW 2.0 vacia — Postgres PDS no configurado o inaccesible: {e}")
                df_tw2 = _pd.DataFrame()
            except Exception as e:
                logger.warning("Run %d: fallo Postgres PDS: %s", run.id, e)
                warnings.append(f"TW 2.0 vacia — error al consultar Postgres PDS: {type(e).__name__}: {str(e)[:200]}")
                df_tw2 = _pd.DataFrame()

            # 2) Ingesta de corresponsales (Excel) — estos son obligatorios
            df_pse = load_pse(pse_path)
            df_efecty = load_efecty(efecty_path)
            df_92380 = load_92380(nine_path)

            # Si TODAS las internas estan vacias, abortar (no tendria sentido conciliar)
            if df_phone.empty and df_tw1.empty and df_tw2.empty:
                raise RuntimeError(
                    "Ninguna base interna esta disponible. "
                    "Revisa la conexion a MySQL alocreditprod y Postgres PDS en el .env. "
                    "Detalles: " + " | ".join(warnings)
                )

            # 3) Motor
            engine = PaymentReconciliationEngine(df_phone, df_tw1, df_tw2, df_pse, df_efecty, df_92380)
            duracion = engine.run()
            kpis = engine.kpis(run.fecha_inicio, run.fecha_fin, duracion)

            # 4) Generar Excel
            excel_bytes = build_workbook(
                df_phone=engine.df_phone, df_tw1=engine.df_tw1, df_tw2=engine.df_tw2,
                df_pse=engine.df_pse, df_efecty=engine.df_efecty, df_92380=engine.df_92380,
                kpis=kpis,
            )
            excel_name = f"conciliacion_pagos_{run.fecha_inicio.strftime('%Y%m%d')}_{run.fecha_fin.strftime('%Y%m%d')}_run{run.id}.xlsx"

            # 5) Persistir items (no-conciliados, ambiguos, etc.)
            self._persist_items(run, engine, kpis)

            # 6) Actualizar el run
            tot = sum(p.total for p in kpis.proveedores)
            con = sum(p.conciliados for p in kpis.proveedores)
            mul = sum(p.multiples for p in kpis.proveedores)
            no = sum(p.no_concilia for p in kpis.proveedores)
            run.status = "OK"
            run.finished_at = datetime.utcnow()
            run.duracion_seg = duracion
            run.total_corresponsales = tot
            run.total_conciliados = con
            run.total_multiples = mul
            run.total_no_concilia = no
            run.valor_total = float(sum(p.valor_total for p in kpis.proveedores))
            run.valor_conciliado = float(sum(p.valor_conciliado for p in kpis.proveedores))
            run.diferencia_internas_vs_corresp = float(kpis.diferencia_internas_vs_corresponsales)
            run.excel_bytes = excel_bytes
            run.excel_filename = excel_name
            run.kpis_json = json.dumps(_kpis_to_dict(kpis), default=str, ensure_ascii=False)
            if warnings:
                run.warnings_json = json.dumps(warnings, ensure_ascii=False)
            self.runs.update(run)

            # 7) Notificacion (best-effort)
            if notify_email_to:
                try:
                    html = build_summary_html(
                        kpis_dict=_kpis_to_dict(kpis),
                        fecha_inicio=run.fecha_inicio, fecha_fin=run.fecha_fin, run_id=run.id,
                    )
                    sent = send_run_summary(
                        to=notify_email_to,
                        subject=f"[Conciliacion Pagos] Run #{run.id} — {tot} pagos / {con} conciliados",
                        body_html=html,
                        excel_bytes=excel_bytes,
                        excel_filename=excel_name,
                    )
                    if sent:
                        run.notified_email = True
                        self.runs.update(run)
                except Exception:
                    logger.exception("Run %d: fallo al enviar notificacion (no aborta el run)", run.id)

            if self.audit:
                self.audit.log(
                    AuditEvent.PAYMENTS_RUN_OK, actor=actor,
                    resource="payments_run", resource_id=str(run.id),
                    payload={
                        "total": tot, "conciliados": con, "multiples": mul, "no_concilia": no,
                        "valor_total": run.valor_total, "valor_conciliado": run.valor_conciliado,
                        "duracion_seg": duracion,
                    },
                )
            return kpis

        except Exception as e:
            logger.exception("Run %d fallo", run.id)
            run.status = "ERROR"
            # Mensaje accionable: tipo de excepcion + descripcion + hint si es comun
            msg = f"{type(e).__name__}: {str(e)[:500]}"
            hint = _build_hint(e)
            if hint:
                msg = f"{msg}\n\nSugerencia: {hint}"
            run.error_message = msg
            run.finished_at = datetime.utcnow()
            if warnings:
                run.warnings_json = json.dumps(warnings, ensure_ascii=False)
            self.runs.update(run)
            if self.audit:
                self.audit.log(
                    AuditEvent.PAYMENTS_RUN_ERROR, actor=actor,
                    resource="payments_run", resource_id=str(run.id),
                    success=False, error_message=str(e),
                )
            raise

    def _persist_items(self, run: PaymentReconciliationRunDBModel, engine: PaymentReconciliationEngine, kpis: KPIs) -> None:
        items: List[PaymentReconciliationItemDBModel] = []
        for it in kpis.no_conciliados:
            items.append(PaymentReconciliationItemDBModel(
                run_id=run.id,
                origen=_short_origen(it.origen),
                estado=_short_estado(it.diagnostico),
                fila_origen=it.fila,
                cus=it.cus,
                cedula=it.cedula,
                valor=float(it.valor or 0),
                fecha=it.fecha,
                fuente_recaudo=it.fuente_recaudo,
                diagnostico=it.diagnostico,
                accion=it.accion,
            ))
        if items:
            self.runs.add_items(items)


def _build_hint(exc: Exception) -> str:
    """Sugiere una solucion accionable basada en el tipo/mensaje de la excepcion."""
    msg = str(exc).lower()
    name = type(exc).__name__

    if "ninguna base interna" in msg:
        return (
            "Configura al menos una de las dos BDs externas en .env "
            "(MYSQL_ALOCREDIT_* o POSTGRES_PDS_*) y reinicia el backend."
        )
    if "postgres pds" in msg and "no esta configurado" in msg:
        return (
            "Rellena POSTGRES_PDS_HOST/USER/PASSWORD/DB en .env y reinicia con "
            "'docker-compose up -d --force-recreate backend'."
        )
    if "mysql" in msg and ("connection" in msg or "host" in msg or "refused" in msg):
        return (
            "Verifica acceso de red a MySQL alocreditprod (57.130.40.1:3306). "
            "El container Docker debe tener salida a internet o estar en la VPN correcta."
        )
    if name in ("FileNotFoundError", "PermissionError"):
        return "Verifica que los uploads se hayan guardado en /app/data/uploads/payments/."
    if "key" in msg and "header" in msg:
        return (
            "El Excel cargado no tiene los encabezados esperados. "
            "Revisa que las hojas sean 'PSE', 'EFECTY' o '92380' y tengan las columnas correctas."
        )
    if "period" in msg or "fecha" in msg:
        return (
            "No se pudieron leer fechas validas en los archivos corresponsales. "
            "Verifica el formato de la columna Fecha (especialmente 92380 que usa DDMMYYYY entero)."
        )
    return ""


def _short_origen(s: str) -> str:
    if "PSE" in s: return "PSE"
    if "EFECTY" in s: return "EFECTY"
    if "92380" in s: return "92380"
    if "phone" in s: return "PHONE"
    if "twist 1" in s: return "TWIST1"
    if "TW2" in s: return "TW2"
    return s


def _short_estado(diag: str) -> str:
    if "Multiples" in diag: return "Multiples"
    return "No concilia"


def _kpis_to_dict(kpis: KPIs) -> dict:
    return {
        "fecha_inicio": kpis.fecha_inicio,
        "fecha_fin": kpis.fecha_fin,
        "proveedores": [asdict(p) for p in kpis.proveedores],
        "internas": [asdict(i) for i in kpis.internas],
        "no_conciliados": [asdict(n) for n in kpis.no_conciliados],
        "diferencia_internas_vs_corresponsales": kpis.diferencia_internas_vs_corresponsales,
        "duracion_segundos": kpis.duracion_segundos,
    }
