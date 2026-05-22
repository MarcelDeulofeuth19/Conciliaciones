"""
Endpoints REST del modulo de Conciliacion de Pagos.

Flujo:
    POST /payments/run        — sube 3 archivos + rango fechas. Si ya existe un run OK
                                con el mismo input_hash (mismo periodo + mismos archivos),
                                devuelve ese resultado cacheado (from_cache=true). Si force=true
                                bypasa el cache.
    GET  /payments/runs       — listado paginado
    GET  /payments/runs/{id}  — detalle con KPIs
    GET  /payments/runs/{id}/items — items filtrables
    GET  /payments/runs/{id}/excel — descarga del .xlsx
    GET  /payments/runs/lookup?fi=...&ff=... — lista runs OK que cubren el periodo
"""

from __future__ import annotations

import json
import logging
import os
import shutil
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from src.infrastructure.database import get_db, SessionLocal, settings
from src.infrastructure.auth.dependencies import require_permission
from src.infrastructure.auth.models import UserDBModel
from src.infrastructure.payment_reconciliation.repository import PaymentReconciliationRunRepository
from src.infrastructure.payment_reconciliation.hashing import compute_input_hash
from src.infrastructure.payment_reconciliation.period import derive_period, PeriodDerivationError
from src.infrastructure.payment_reconciliation.excel_loader import load_pse, load_efecty, load_92380
from src.application.payment_reconciliation.use_cases import RunPaymentReconciliationUseCase
from src.application.audit_service import AuditService
from src.infrastructure.auth.audit_events import AuditEvent

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/payments", tags=["Payment Reconciliation"])

UPLOAD_SUBDIR = "payments"


def _save_upload(file: UploadFile, prefix: str) -> str:
    base = os.path.join(settings.UPLOAD_DIR, UPLOAD_SUBDIR)
    os.makedirs(base, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d%H%M%S%f")
    path = os.path.join(base, f"{ts}_{prefix}_{file.filename}")
    with open(path, "wb") as f:
        shutil.copyfileobj(file.file, f)
    return path


def _run_in_background(
    run_id: int, pse_path: str, efecty_path: str, nine_path: str,
    notify_to: Optional[List[str]], input_hash: str,
):
    db = SessionLocal()
    try:
        repo = PaymentReconciliationRunRepository(db)
        run = repo.get(run_id)
        if not run:
            logger.error("Background run %d not found", run_id)
            return
        uc = RunPaymentReconciliationUseCase(repo, audit=AuditService(db))
        try:
            uc.execute(
                run=run,
                pse_path=pse_path, efecty_path=efecty_path, nine_path=nine_path,
                notify_email_to=notify_to,
                input_hash=input_hash,
            )
        except Exception:
            logger.exception("Background run %d falló (ya persistido en BD)", run_id)
    finally:
        db.close()


# ============================================================
# POST /payments/run — disparar (o servir desde cache)
# ============================================================
def _ip_of(req=None):
    # Helper privado para tomar IP en endpoints que no reciben Request directo
    try:
        from fastapi import Request as _R
        if isinstance(req, _R):
            xfwd = req.headers.get("x-forwarded-for")
            return xfwd.split(",")[0].strip() if xfwd else (req.client.host if req.client else None)
    except Exception:
        pass
    return None


@router.post("/run")
async def run_reconciliation(
    background: BackgroundTasks,
    pse: UploadFile = File(..., description="Archivo Excel PSE"),
    efecty: UploadFile = File(..., description="Archivo Excel EFECTY"),
    bancolombia_92380: UploadFile = File(..., description="Archivo Excel 92380 / Bancolombia A la Mano"),
    notify_to: Optional[str] = Form(None, description="CSV de correos a notificar al terminar"),
    force: bool = Form(False, description="Si true, ignora el cache y re-ejecuta"),
    user: UserDBModel = Depends(require_permission("payments:execute")),
    db: Session = Depends(get_db),
):
    """
    Inicia una conciliacion de pagos:
    1) Recibe los 3 archivos corresponsales (PSE/EFECTY/92380).
    2) Deriva el periodo (fecha_inicio, fecha_fin) leyendo min/max de fechas en los archivos.
    3) Ejecuta las queries SQL (MySQL alocreditprod + Postgres PDS) con ese periodo
       para generar las 3 bases internas (PHONE, TWIST 1.0, TW 2.0).
    4) Cruza con el motor (puerto fiel del macro VBA).
    5) Si los 3 archivos son byte-iguales a un run anterior OK, sirve cache.

    El usuario NO digita fechas — la fuente de verdad son los archivos.
    """
    # 1) Guardar uploads
    pse_path = _save_upload(pse, "pse")
    efecty_path = _save_upload(efecty, "efecty")
    nine_path = _save_upload(bancolombia_92380, "92380")

    # 2) Derivar el periodo desde los archivos (sin input del usuario)
    try:
        df_pse_preview = load_pse(pse_path)
        df_efecty_preview = load_efecty(efecty_path)
        df_92380_preview = load_92380(nine_path)
        fi, ff = derive_period(
            df_pse=df_pse_preview,
            df_efecty=df_efecty_preview,
            df_92380=df_92380_preview,
        )
    except PeriodDerivationError as e:
        raise HTTPException(status_code=422, detail=f"No se pudo derivar el periodo de los archivos: {e}")
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Error leyendo archivos: {e}")

    # 3) Hash determinista del input (3 archivos + periodo derivado)
    input_hash = compute_input_hash(
        fecha_inicio=fi, fecha_fin=ff,
        pse_path=pse_path, efecty_path=efecty_path, nine_path=nine_path,
    )

    repo = PaymentReconciliationRunRepository(db)

    # 3) Cache lookup
    cached = None
    if not force:
        cached = repo.find_cached_ok(input_hash)
    if cached is not None:
        # Registrar un "run virtual" que apunta al original — para trazabilidad
        # del usuario que pidio la conciliacion, sin re-computar.
        virtual = repo.create(
            user_id=user.id,
            user_email=user.email,
            fecha_inicio=fi,
            fecha_fin=ff,
            status="OK",
            input_hash=input_hash,
            served_from_cache_of=cached.id,
            started_at=datetime.utcnow(),
            finished_at=datetime.utcnow(),
            duracion_seg=0.0,
            total_corresponsales=cached.total_corresponsales,
            total_conciliados=cached.total_conciliados,
            total_multiples=cached.total_multiples,
            total_no_concilia=cached.total_no_concilia,
            valor_total=cached.valor_total,
            valor_conciliado=cached.valor_conciliado,
            diferencia_internas_vs_corresp=cached.diferencia_internas_vs_corresp,
            excel_bytes=cached.excel_bytes,
            excel_filename=cached.excel_filename,
            kpis_json=cached.kpis_json,
        )
        # limpiar uploads ya que no los necesitamos
        for p in (pse_path, efecty_path, nine_path):
            try:
                os.remove(p)
            except OSError:
                pass

        age_days = (datetime.utcnow() - cached.finished_at).days if cached.finished_at else None

        # Audit: cache hit
        AuditService(db).log(
            AuditEvent.PAYMENTS_CACHE_HIT, actor=user,
            resource="payments_run", resource_id=str(virtual.id),
            payload={
                "served_from": cached.id,
                "fecha_inicio": fi.isoformat(),
                "fecha_fin": ff.isoformat(),
                "cache_age_days": age_days,
            },
        )

        return {
            "run_id": virtual.id,
            "status": "OK",
            "from_cache": True,
            "cached_run_id": cached.id,
            "cached_run_age_days": age_days,
            "message": f"Resultado servido desde cache (run #{cached.id})",
        }

    # 4) Sin cache → crear run y encolar
    notify_list: Optional[List[str]] = None
    if notify_to:
        notify_list = [e.strip() for e in notify_to.split(",") if e.strip()]

    run = repo.create(
        user_id=user.id,
        user_email=user.email,
        fecha_inicio=fi,
        fecha_fin=ff,
        status="QUEUED",
        input_hash=input_hash,
    )
    AuditService(db).log(
        AuditEvent.PAYMENTS_RUN_QUEUED, actor=user, resource="payments_run", resource_id=str(run.id),
        payload={
            "fecha_inicio": fi.isoformat(),
            "fecha_fin": ff.isoformat(),
            "period_derived_from_files": True,
            "input_hash": input_hash[:12],
        },
    )
    background.add_task(_run_in_background, run.id, pse_path, efecty_path, nine_path, notify_list, input_hash)
    return {"run_id": run.id, "status": "QUEUED", "from_cache": False}


# ============================================================
# GET /payments/runs/lookup — busca por periodo (overlap)
# ============================================================
@router.get("/runs/lookup")
def lookup_period(
    fecha_inicio: str,
    fecha_fin: str,
    _: UserDBModel = Depends(require_permission("payments:view")),
    db: Session = Depends(get_db),
):
    try:
        fi = datetime.fromisoformat(fecha_inicio.replace("Z", "+00:00")).replace(tzinfo=None)
        ff = datetime.fromisoformat(fecha_fin.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        raise HTTPException(status_code=400, detail="Formato de fecha invalido")
    items = PaymentReconciliationRunRepository(db).list_for_period(fi, ff)
    return {
        "items": [{
            "id": r.id,
            "fecha_inicio": r.fecha_inicio, "fecha_fin": r.fecha_fin,
            "user_email": r.user_email, "finished_at": r.finished_at,
            "duracion_seg": r.duracion_seg, "total_conciliados": r.total_conciliados,
            "total_multiples": r.total_multiples, "total_no_concilia": r.total_no_concilia,
            "input_hash": r.input_hash,
            "served_from_cache_of": r.served_from_cache_of,
        } for r in items],
    }


# ============================================================
# GET /payments/runs — listado
# ============================================================
@router.get("/runs")
def list_runs(
    page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100),
    _: UserDBModel = Depends(require_permission("payments:view")),
    db: Session = Depends(get_db),
):
    items, total = PaymentReconciliationRunRepository(db).list(skip=(page - 1) * size, limit=size)
    return {
        "items": [{
            "id": r.id,
            "user_email": r.user_email,
            "fecha_inicio": r.fecha_inicio,
            "fecha_fin": r.fecha_fin,
            "status": r.status,
            "error_message": r.error_message,
            "started_at": r.started_at,
            "finished_at": r.finished_at,
            "duracion_seg": r.duracion_seg,
            "total_corresponsales": r.total_corresponsales,
            "total_conciliados": r.total_conciliados,
            "total_multiples": r.total_multiples,
            "total_no_concilia": r.total_no_concilia,
            "valor_total": r.valor_total,
            "valor_conciliado": r.valor_conciliado,
            "diferencia_internas_vs_corresp": r.diferencia_internas_vs_corresp,
            "excel_disponible": r.excel_bytes is not None,
            "notified_email": r.notified_email,
            "input_hash": r.input_hash,
            "served_from_cache_of": r.served_from_cache_of,
            "warnings": json.loads(r.warnings_json) if r.warnings_json else [],
        } for r in items],
        "total": total, "page": page, "size": size,
    }


# ============================================================
# GET /payments/runs/{id} — detalle
# ============================================================
@router.get("/runs/{run_id}")
def get_run(
    run_id: int,
    _: UserDBModel = Depends(require_permission("payments:view")),
    db: Session = Depends(get_db),
):
    run = PaymentReconciliationRunRepository(db).get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run no existe")
    kpis = None
    if run.kpis_json:
        try:
            kpis = json.loads(run.kpis_json)
        except Exception:
            pass
    return {
        "id": run.id,
        "status": run.status,
        "error_message": run.error_message,
        "fecha_inicio": run.fecha_inicio,
        "fecha_fin": run.fecha_fin,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "duracion_seg": run.duracion_seg,
        "excel_disponible": run.excel_bytes is not None,
        "notified_email": run.notified_email,
        "input_hash": run.input_hash,
        "served_from_cache_of": run.served_from_cache_of,
        "warnings": json.loads(run.warnings_json) if run.warnings_json else [],
        "kpis": kpis,
    }


# ============================================================
# GET /payments/runs/{id}/items — drill-down
# ============================================================
@router.get("/runs/{run_id}/items")
def list_items(
    run_id: int,
    page: int = Query(1, ge=1), size: int = Query(100, ge=1, le=1000),
    estado: Optional[str] = None, origen: Optional[str] = None,
    _: UserDBModel = Depends(require_permission("payments:view")),
    db: Session = Depends(get_db),
):
    repo = PaymentReconciliationRunRepository(db)
    run = repo.get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run no existe")
    # Si es un run servido por cache, los items estan en el run original
    target_id = run.served_from_cache_of or run.id
    items, total = repo.items_for_run(target_id, estado=estado, origen=origen, skip=(page - 1) * size, limit=size)
    return {
        "items": [{
            "id": i.id, "origen": i.origen, "estado": i.estado, "fila_origen": i.fila_origen,
            "cus": i.cus, "cedula": i.cedula, "valor": i.valor, "fecha": i.fecha,
            "contrato_recup": i.contrato_recup, "metodo_match": i.metodo_match,
            "fuente_recaudo": i.fuente_recaudo, "diagnostico": i.diagnostico, "accion": i.accion,
        } for i in items],
        "total": total, "page": page, "size": size,
    }


# ============================================================
# GET /payments/runs/{id}/excel — descarga
# ============================================================
@router.get("/runs/{run_id}/excel")
def download_excel(
    run_id: int,
    actor: UserDBModel = Depends(require_permission("payments:download")),
    db: Session = Depends(get_db),
):
    run = PaymentReconciliationRunRepository(db).get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run no existe")
    if not run.excel_bytes:
        raise HTTPException(status_code=409, detail=f"Run en estado {run.status}, sin Excel disponible")
    filename = run.excel_filename or f"conciliacion_pagos_run{run.id}.xlsx"
    AuditService(db).log(
        AuditEvent.PAYMENTS_EXCEL_DOWNLOADED, actor=actor,
        resource="payments_run", resource_id=str(run.id),
        payload={"filename": filename, "size": len(run.excel_bytes)},
    )
    return Response(
        content=run.excel_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ============================================================
# POST /payments/runs/{id}/notify
# ============================================================
@router.post("/runs/{run_id}/notify")
def notify_run(
    run_id: int,
    to: List[str],
    actor: UserDBModel = Depends(require_permission("payments:notify")),
    db: Session = Depends(get_db),
):
    repo = PaymentReconciliationRunRepository(db)
    run = repo.get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run no existe")
    if run.status != "OK":
        raise HTTPException(status_code=409, detail=f"Run en estado {run.status}, no se puede notificar")
    from src.infrastructure.payment_reconciliation.smtp_notifier import send_run_summary, build_summary_html
    try:
        kpis_dict = json.loads(run.kpis_json) if run.kpis_json else {}
        html = build_summary_html(kpis_dict=kpis_dict, fecha_inicio=run.fecha_inicio, fecha_fin=run.fecha_fin, run_id=run.id)
        sent = send_run_summary(
            to=to,
            subject=f"[Conciliacion Pagos] Run #{run.id} (re-enviado)",
            body_html=html,
            excel_bytes=run.excel_bytes,
            excel_filename=run.excel_filename,
        )
        if sent:
            run.notified_email = True
            repo.update(run)
            AuditService(db).log(
                AuditEvent.PAYMENTS_NOTIFY_SENT, actor=actor,
                resource="payments_run", resource_id=str(run.id),
                payload={"to": to, "count": len(to)},
            )
        return {"sent": sent}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error enviando correo: {e}")
