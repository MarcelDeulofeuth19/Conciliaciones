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
from datetime import datetime, timedelta
from typing import List, Optional
from zoneinfo import ZoneInfo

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
from src.infrastructure.security_helpers import safe_path_under, sanitize_filename, stream_upload_to_disk

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/payments", tags=["Payment Reconciliation"])

UPLOAD_SUBDIR = "payments"
ALLOWED_EXCEL_EXTS = {".xlsx", ".xls"}


async def _save_upload(file: UploadFile, prefix: str) -> str:
    """Sanitiza filename, valida extensión, guarda con streaming + size guard."""
    base = os.path.join(settings.UPLOAD_DIR, UPLOAD_SUBDIR)
    os.makedirs(base, exist_ok=True)

    safe_name = sanitize_filename(file.filename)
    _, ext = os.path.splitext(safe_name)
    if ext.lower() not in ALLOWED_EXCEL_EXTS:
        raise HTTPException(status_code=400, detail="extension_not_allowed")

    safe_prefix = sanitize_filename(prefix, default="upload")
    ts = datetime.now().strftime("%Y%m%d%H%M%S%f")
    target_name = f"{ts}_{safe_prefix}_{safe_name}"
    path = safe_path_under(base, target_name)

    try:
        await stream_upload_to_disk(file, path, max_bytes=settings.MAX_UPLOAD_SIZE)
    except HTTPException:
        raise
    except Exception:
        logger.exception("payments_upload_failed name=%s", safe_name)
        if os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass
        raise HTTPException(status_code=500, detail="upload_failed")
    return path


def _user_can_view_run(run, actor: UserDBModel) -> bool:
    """IDOR guard: solo Admin/Auditor ven runs ajenos. Otros roles solo los propios."""
    role = (actor.role.name if actor.role else "") or ""
    if role in ("Admin", "Auditor"):
        return True
    return run.user_id == actor.id


def _run_in_background(
    run_id: int, pse_path: str, efecty_path: str, nine_path: str,
    notify_to: Optional[List[str]], input_hash: str,
    phone_path: Optional[str] = None, tw1_path: Optional[str] = None, tw2_path: Optional[str] = None,
    force_live_internas: bool = False,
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
                phone_path=phone_path, tw1_path=tw1_path, tw2_path=tw2_path,
                notify_email_to=notify_to,
                input_hash=input_hash,
                force_live_internas=force_live_internas,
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
    pagos_phone: Optional[UploadFile] = File(None, description="(Modo VBA) Excel 'Pagos phone BO (97)' — si viene, NO se consulta MySQL"),
    pagos_twist1: Optional[UploadFile] = File(None, description="(Modo VBA) Excel 'Pagos twist 1'"),
    pagos_tw2: Optional[UploadFile] = File(None, description="(Modo VBA) Excel 'Pagos Twist 2 BO (5)'"),
    fecha_inicio: Optional[str] = Form(None, description="Fecha de inicio (YYYY-MM-DD o ISO). Si se omite, se deriva de los archivos."),
    fecha_fin: Optional[str] = Form(None, description="Fecha fin (YYYY-MM-DD o ISO). Si se omite, se deriva de los archivos."),
    notify_to: Optional[str] = Form(None, description="CSV de correos a notificar al terminar"),
    force: bool = Form(False, description="Si true, ignora el cache y re-ejecuta"),
    user: UserDBModel = Depends(require_permission("payments:execute")),
    db: Session = Depends(get_db),
):
    """
    Inicia una conciliacion de pagos:
    1) Recibe los 3 archivos corresponsales (PSE/EFECTY/92380).
    2) Periodo: si el usuario envia fecha_inicio/fecha_fin, se usan esos (siempre).
       Solo como fallback (no llegan del cliente) se deriva del min/max de los archivos.
    3) Ejecuta las queries SQL (MySQL alocreditprod + Postgres PDS) con ese periodo
       para generar las 3 bases internas (PHONE, TWIST 1.0, TW 2.0).
    4) Cruza con el motor (puerto fiel del macro VBA).
    5) Si los 3 archivos son byte-iguales a un run anterior OK, sirve cache.
    """
    # 1) Guardar uploads (con sanitización + size guard)
    pse_path = await _save_upload(pse, "pse")
    efecty_path = await _save_upload(efecty, "efecty")
    nine_path = await _save_upload(bancolombia_92380, "92380")

    # (Modo VBA) Internas opcionales — si vienen las 3, se usan en lugar de MySQL.
    phone_path: Optional[str] = None
    tw1_path: Optional[str] = None
    tw2_path: Optional[str] = None
    internas_provistas = pagos_phone is not None or pagos_twist1 is not None or pagos_tw2 is not None
    if internas_provistas:
        if not (pagos_phone and pagos_twist1 and pagos_tw2):
            raise HTTPException(
                status_code=400,
                detail="Para el modo VBA hay que subir las 3 internas: pagos_phone, pagos_twist1, pagos_tw2",
            )
        phone_path = await _save_upload(pagos_phone, "pagos_phone")
        tw1_path = await _save_upload(pagos_twist1, "pagos_twist1")
        tw2_path = await _save_upload(pagos_tw2, "pagos_tw2")

    # 2) Periodo: prioridad absoluta a las fechas del usuario.
    #    Solo si NO vienen del cliente caemos al derive_period (min/max de los archivos).
    fi: Optional[datetime] = None
    ff: Optional[datetime] = None
    if fecha_inicio and fecha_fin:
        try:
            fi_raw = datetime.fromisoformat(fecha_inicio.replace("Z", "+00:00")).replace(tzinfo=None)
            ff_raw = datetime.fromisoformat(fecha_fin.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=f"Formato de fecha invalido: {e}")
        # Normalizar al convenio interno: inicio=00:00 del dia, fin=00:00 del dia+1 (SQL usa '<' exclusivo)
        fi = datetime(fi_raw.year, fi_raw.month, fi_raw.day, 0, 0, 0)
        ff = datetime(ff_raw.year, ff_raw.month, ff_raw.day, 0, 0, 0) + timedelta(days=1)
        if ff <= fi:
            raise HTTPException(status_code=422, detail="fecha_fin debe ser >= fecha_inicio")
    else:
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

    # 3) Hash determinista del input (3 archivos corresponsales + periodo + internas si vienen)
    input_hash = compute_input_hash(
        fecha_inicio=fi, fecha_fin=ff,
        pse_path=pse_path, efecty_path=efecty_path, nine_path=nine_path,
    )
    if internas_provistas:
        # Incluir las internas en el hash para que el cache distinga corridas con/sin Excel internos.
        import hashlib as _hashlib
        h = _hashlib.sha256(input_hash.encode("utf-8"))
        for p in (phone_path, tw1_path, tw2_path):
            with open(p, "rb") as fh:
                for chunk in iter(lambda: fh.read(65536), b""):
                    h.update(chunk)
        input_hash = h.hexdigest()

    repo = PaymentReconciliationRunRepository(db)

    # 3) Si el periodo incluye HOY (zona Bogota), las internas pueden seguir
    # llegando durante el dia: bypass automatico del cache de runs y del snapshot
    # del job de las 5am — siempre regeneramos con datos frescos.
    # OJO: ff es limite EXCLUSIVO (00:00 del dia siguiente al ultimo dia inclusivo).
    # Si el ultimo dia inclusivo es HOY -> ff.date() == hoy+1 -> usar '>' estricto.
    today_local = datetime.now(ZoneInfo(settings.TZ)).date()
    period_includes_today = ff.date() > today_local
    if period_includes_today:
        force = True
    force_live_internas = period_includes_today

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
        cleanup_paths = [pse_path, efecty_path, nine_path]
        if internas_provistas:
            cleanup_paths.extend([phone_path, tw1_path, tw2_path])
        for p in cleanup_paths:
            if not p:
                continue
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

    # 3.5) Deduplicacion contra dobles-submits: si ya hay un run con este mismo
    # input_hash en QUEUED/RUNNING, devolvemos ese mismo en lugar de encolar otro.
    inflight = repo.find_inflight(input_hash)
    if inflight is not None:
        # Limpiar los uploads que recien acabamos de guardar (no se necesitan)
        cleanup_paths = [pse_path, efecty_path, nine_path]
        if internas_provistas:
            cleanup_paths.extend([phone_path, tw1_path, tw2_path])
        for p in cleanup_paths:
            if not p:
                continue
            try:
                os.remove(p)
            except OSError:
                pass
        return {
            "run_id": inflight.id,
            "status": inflight.status,
            "from_cache": False,
            "deduplicated": True,
            "message": f"Ya hay un run en curso con los mismos inputs (run #{inflight.id})",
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
    background.add_task(
        _run_in_background, run.id, pse_path, efecty_path, nine_path, notify_list, input_hash,
        phone_path, tw1_path, tw2_path, force_live_internas,
    )
    return {
        "run_id": run.id,
        "status": "QUEUED",
        "from_cache": False,
        "live_internas": force_live_internas,
        "period_includes_today": period_includes_today,
        "modo": "VBA (Excel internas)" if internas_provistas else "MySQL/PostgresPDS (legacy)",
    }


# ============================================================
# GET /payments/runs/lookup — busca por periodo (overlap)
# ============================================================
@router.get("/runs/lookup")
def lookup_period(
    fecha_inicio: str,
    fecha_fin: str,
    actor: UserDBModel = Depends(require_permission("payments:view")),
    db: Session = Depends(get_db),
):
    try:
        fi = datetime.fromisoformat(fecha_inicio.replace("Z", "+00:00")).replace(tzinfo=None)
        ff = datetime.fromisoformat(fecha_fin.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        raise HTTPException(status_code=400, detail="Formato de fecha invalido")
    items = PaymentReconciliationRunRepository(db).list_for_period(fi, ff)
    # IDOR: filtrar runs ajenos si el rol no es Admin/Auditor
    items = [r for r in items if _user_can_view_run(r, actor)]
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
    actor: UserDBModel = Depends(require_permission("payments:view")),
    db: Session = Depends(get_db),
):
    items, total = PaymentReconciliationRunRepository(db).list(skip=(page - 1) * size, limit=size)
    # IDOR: ocultar runs ajenos si no es Admin/Auditor (recortamos la página y el total visible)
    role = (actor.role.name if actor.role else "") or ""
    if role not in ("Admin", "Auditor"):
        items = [r for r in items if r.user_id == actor.id]
        total = len(items)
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
    actor: UserDBModel = Depends(require_permission("payments:view")),
    db: Session = Depends(get_db),
):
    run = PaymentReconciliationRunRepository(db).get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run no existe")
    if not _user_can_view_run(run, actor):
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
    actor: UserDBModel = Depends(require_permission("payments:view")),
    db: Session = Depends(get_db),
):
    repo = PaymentReconciliationRunRepository(db)
    run = repo.get(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run no existe")
    if not _user_can_view_run(run, actor):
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
    if not _user_can_view_run(run, actor):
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
    if not _user_can_view_run(run, actor):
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


# ============================================================
# Cache de pagos internos (poblado por el job de las 5am)
# ============================================================
@router.post("/cache/refresh")
def trigger_cache_refresh(
    desde: Optional[str] = None,
    hasta: Optional[str] = None,
    actor: UserDBModel = Depends(require_permission("payments:execute")),
    db: Session = Depends(get_db),
):
    """Fuerza un refresh del cache local de pagos internos.
    Si no se pasa desde/hasta, usa la ventana por defecto (ultimos 7 dias).
    Si se pasan, hace backfill del rango exacto solicitado."""
    from src.infrastructure.payment_reconciliation.cache_internal import (
        refresh_cache, refresh_cache_default_window,
    )
    if desde and hasta:
        try:
            fi = datetime.fromisoformat(desde.replace("Z", "+00:00")).replace(tzinfo=None)
            ff = datetime.fromisoformat(hasta.replace("Z", "+00:00")).replace(tzinfo=None)
        except ValueError:
            raise HTTPException(status_code=400, detail="Formato de fecha invalido (ISO 8601)")
        if ff <= fi:
            raise HTTPException(status_code=400, detail="hasta debe ser > desde")
        result = refresh_cache(desde=fi, hasta=ff, triggered_by=actor.email)
    else:
        result = refresh_cache_default_window(triggered_by=actor.email)
    AuditService(db).log(
        AuditEvent.PAYMENTS_CACHE_HIT if result.get("status") == "OK" else AuditEvent.PAYMENTS_RUN_OK,
        actor=actor, resource="payments_cache_refresh",
        resource_id=str(result.get("refresh_id")),
        payload=result,
    )
    return result


@router.get("/cache/status")
def get_cache_status(
    _: UserDBModel = Depends(require_permission("payments:view")),
):
    """Devuelve estado del cache local: conteo por source, rango cubierto, ultimo refresh."""
    from src.infrastructure.payment_reconciliation.cache_internal import cache_status
    return cache_status()

