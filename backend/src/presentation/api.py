from __future__ import annotations

import datetime
import json
import logging
import os
from decimal import Decimal
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.application.use_cases import ExecuteConciliationUseCase
from src.domain.entities import (
    ConciliationConfig, ConciliationSummary, DataSource, DataSourceCreate,
    DataSourceResponse, MappingRuleCreate, MappingRuleResponse,
)
from src.infrastructure.auth.dependencies import require_permission
from src.infrastructure.auth.models import UserDBModel
from src.infrastructure.database import get_db, settings
from src.infrastructure.models import (
    ConciliationResultDBModel, DataSourceDBModel, MappingRuleDBModel,
)
from src.infrastructure.parsers import ApiParser, CsvParser, JsonParser, XlsxParser
from src.infrastructure.repository import PostgresResultRepository
from src.infrastructure.security_helpers import (
    assert_safe_external_url, safe_path_under, sanitize_filename, stream_upload_to_disk,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/conciliation", tags=["Conciliation"])

TZ = ZoneInfo(settings.TZ)

ALLOWED_UPLOAD_EXTS = {".csv", ".xlsx", ".xls", ".json"}


def get_execute_use_case(db: Session = Depends(get_db)):
    repository = PostgresResultRepository(db)
    readers = [JsonParser(), XlsxParser(), ApiParser(), CsvParser()]
    return ExecuteConciliationUseCase(readers=readers, repository=repository)


# ============================================================
# Execute conciliation
# ============================================================
@router.post("/execute", response_model=ConciliationSummary)
def execute_conciliation_manual(
    config: ConciliationConfig,
    use_case: ExecuteConciliationUseCase = Depends(get_execute_use_case),
    _: UserDBModel = Depends(require_permission("conciliation:execute")),
):
    try:
        return use_case.execute(config)
    except Exception:
        logger.exception("execute_manual_failed")
        raise HTTPException(status_code=500, detail="execution_failed")


class ExecuteRuleResponse(BaseModel):
    message: str
    status: str


@router.post("/execute/{rule_id}")
def execute_rule_by_id(
    rule_id: int,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    db: Session = Depends(get_db),
    _: UserDBModel = Depends(require_permission("conciliation:execute")),
):
    rule = db.query(MappingRuleDBModel).filter(MappingRuleDBModel.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="rule_not_found")

    source_a = db.query(DataSourceDBModel).filter(DataSourceDBModel.nombre == rule.fuente_a).first()
    source_b = db.query(DataSourceDBModel).filter(DataSourceDBModel.nombre == rule.fuente_b).first()
    if not source_a or not source_b:
        raise HTTPException(status_code=400, detail="sources_missing")

    if start_date and end_date:
        try:
            date_inicio = datetime.datetime.fromisoformat(start_date.replace("Z", "+00:00"))
            date_fin = datetime.datetime.fromisoformat(end_date.replace("Z", "+00:00"))
        except ValueError:
            raise HTTPException(status_code=400, detail="invalid_date_format")
        if date_inicio.tzinfo is None:
            date_inicio = date_inicio.replace(tzinfo=TZ)
        if date_fin.tzinfo is None:
            date_fin = date_fin.replace(tzinfo=TZ)
    else:
        try:
            h_ini, m_ini = map(int, rule.hora_inicio.split(":"))
            h_fin, m_fin = map(int, rule.hora_fin.split(":"))
        except Exception:
            h_ini, m_ini, h_fin, m_fin = 0, 0, 23, 59
        now = datetime.datetime.now(TZ)
        date_inicio = (now - datetime.timedelta(days=rule.dias_atras_inicio)).replace(
            hour=h_ini, minute=m_ini, second=0, microsecond=0
        )
        date_fin = (now - datetime.timedelta(days=rule.dias_atras_fin)).replace(
            hour=h_fin, minute=m_fin, second=59, microsecond=999999
        )

    repository = PostgresResultRepository(db)
    readers = [JsonParser(), XlsxParser(), ApiParser(), CsvParser()]
    use_case = ExecuteConciliationUseCase(readers=readers, repository=repository)

    config = ConciliationConfig(
        nombre_cruce=f"MANUAL - {rule.nombre}",
        fuente_a=DataSource(
            nombre=source_a.nombre,
            formato=source_a.formato.split(" ")[0].lower(),
            ruta_o_url=source_a.ruta_o_url,
        ),
        fuente_b=DataSource(
            nombre=source_b.nombre,
            formato=source_b.formato.split(" ")[0].lower(),
            ruta_o_url=source_b.ruta_o_url,
        ),
        campos_llave_a=[k.strip() for k in rule.llaves_a.split(",")],
        campos_llave_b=[k.strip() for k in rule.llaves_b.split(",")],
        tolerancia_monto=rule.tolerancia,
        fecha_inicio=date_inicio,
        fecha_fin=date_fin,
    )

    try:
        summary = use_case.execute(config)
        return {"message": "ok", "status": "ok", "summary": summary.dict()}
    except Exception:
        logger.exception("execute_by_id_failed rule_id=%s", rule_id)
        raise HTTPException(status_code=500, detail="execution_failed")


# ============================================================
# History
# ============================================================
@router.get("/history")
def get_conciliation_history(
    page: int = Query(1, ge=1),
    size: int = Query(10, ge=1, le=100),
    cruce: Optional[str] = None,
    estado: Optional[str] = None,
    fecha_inicio: Optional[datetime.datetime] = None,
    fecha_fin: Optional[datetime.datetime] = None,
    db: Session = Depends(get_db),
    _: UserDBModel = Depends(require_permission("conciliation:history:read")),
):
    filtros = []
    if cruce:
        cruces_list = [c.strip() for c in cruce.split(",") if c.strip()]
        cruce_filters = [ConciliationResultDBModel.nombre_cruce.like(f"%{c}%") for c in cruces_list]
        filtros.append(or_(*cruce_filters))
    if fecha_inicio:
        filtros.append(ConciliationResultDBModel.fecha_ejecucion >= fecha_inicio)
    if fecha_fin:
        filtros.append(ConciliationResultDBModel.fecha_ejecucion <= fecha_fin)
    if estado == "Exitoso":
        filtros.append(ConciliationResultDBModel.total_diferencias == 0)
    elif estado == "Con Diferencias":
        filtros.append(ConciliationResultDBModel.total_diferencias > 0)

    base_query = db.query(ConciliationResultDBModel)
    stats_query = db.query(
        func.count(ConciliationResultDBModel.id).label("total_ejecuciones"),
        func.sum(ConciliationResultDBModel.total_exitosos).label("total_exitosos"),
        func.sum(ConciliationResultDBModel.total_diferencias).label("total_diferencias"),
    )

    if filtros:
        base_query = base_query.filter(and_(*filtros))
        stats_query = stats_query.filter(and_(*filtros))

    global_stats = stats_query.first()
    total_items = base_query.count()

    results = (
        base_query.order_by(ConciliationResultDBModel.fecha_ejecucion.desc())
        .offset((page - 1) * size)
        .limit(size)
        .all()
    )

    history = [{
        "id": r.id,
        "nombre_cruce": r.nombre_cruce,
        "fecha_ejecucion": r.fecha_ejecucion,
        "total_registros_a": r.total_registros_a,
        "total_registros_b": r.total_registros_b,
        "total_exitosos": r.total_exitosos,
        "total_diferencias": r.total_diferencias,
        "total_faltantes_a": r.total_faltantes_a,
        "total_faltantes_b": r.total_faltantes_b,
    } for r in results]

    return {
        "items": history, "total": total_items, "page": page, "size": size,
        "global_stats": {
            "total_ejecuciones": global_stats.total_ejecuciones or 0,
            "total_exitosos": global_stats.total_exitosos or 0,
            "total_diferencias": global_stats.total_diferencias or 0,
        },
    }


@router.get("/history/{execution_id}")
def get_conciliation_history_detail(
    execution_id: int,
    db: Session = Depends(get_db),
    _: UserDBModel = Depends(require_permission("conciliation:history:read")),
):
    result = db.query(ConciliationResultDBModel).filter(ConciliationResultDBModel.id == execution_id).first()
    if not result:
        raise HTTPException(status_code=404, detail="execution_not_found")

    detalles_list = []
    if getattr(result, "detalles", None):
        try:
            detalles_list = json.loads(result.detalles)
        except (ValueError, TypeError):
            detalles_list = []

    return {
        "id": result.id,
        "nombre_cruce": result.nombre_cruce,
        "fecha_ejecucion": result.fecha_ejecucion,
        "total_registros_a": result.total_registros_a,
        "total_registros_b": result.total_registros_b,
        "total_exitosos": result.total_exitosos,
        "total_diferencias": result.total_diferencias,
        "total_faltantes_a": result.total_faltantes_a,
        "total_faltantes_b": result.total_faltantes_b,
        "detalles": detalles_list,
    }


# ============================================================
# Data sources
# ============================================================
@router.get("/sources", response_model=list[DataSourceResponse])
def get_sources(
    db: Session = Depends(get_db),
    _: UserDBModel = Depends(require_permission("sources:read")),
):
    return db.query(DataSourceDBModel).all()


@router.post("/sources/upload")
async def upload_source_file(
    file: UploadFile = File(...),
    _: UserDBModel = Depends(require_permission("sources:upload")),
):
    """Sube un archivo transaccional con sanitización, allowlist de ext y
    límite de tamaño streaming."""
    upload_dir = settings.UPLOAD_DIR
    os.makedirs(upload_dir, exist_ok=True)

    safe_name = sanitize_filename(file.filename)
    _, ext = os.path.splitext(safe_name)
    if ext.lower() not in ALLOWED_UPLOAD_EXTS:
        raise HTTPException(status_code=400, detail="extension_not_allowed")

    timestamp = datetime.datetime.now(TZ).strftime("%Y%m%d%H%M%S")
    target_name = f"{timestamp}_{safe_name}"
    file_path = safe_path_under(upload_dir, target_name)

    try:
        await stream_upload_to_disk(file, file_path, max_bytes=settings.MAX_UPLOAD_SIZE)
    except HTTPException:
        raise
    except Exception:
        logger.exception("upload_failed name=%s", safe_name)
        if os.path.exists(file_path):
            try:
                os.remove(file_path)
            except OSError:
                pass
        raise HTTPException(status_code=500, detail="upload_failed")

    return {"status": "ok", "message": "file_uploaded", "path": file_path}


@router.post("/sources", response_model=DataSourceResponse)
def create_source(
    source: DataSourceCreate,
    db: Session = Depends(get_db),
    _: UserDBModel = Depends(require_permission("sources:write")),
):
    """Sin mass-assignment: campos explícitos. `estado` lo setea el servidor a
    'Inactivo'; activar requiere PATCH /sources/{id}/estado dedicado."""
    db_source = DataSourceDBModel(
        nombre=source.nombre,
        formato=source.formato,
        ruta_o_url=source.ruta_o_url,
        estado="Inactivo",
    )
    try:
        db.add(db_source)
        db.commit()
        db.refresh(db_source)
        return db_source
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="source_name_exists")


@router.put("/sources/{source_id}", response_model=DataSourceResponse)
def update_source(
    source_id: int,
    source: DataSourceCreate,
    db: Session = Depends(get_db),
    _: UserDBModel = Depends(require_permission("sources:write")),
):
    db_source = db.query(DataSourceDBModel).filter(DataSourceDBModel.id == source_id).first()
    if not db_source:
        raise HTTPException(status_code=404, detail="source_not_found")
    db_source.nombre = source.nombre
    db_source.formato = source.formato
    db_source.ruta_o_url = source.ruta_o_url
    try:
        db.commit()
        db.refresh(db_source)
        return db_source
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="source_name_collision")


class SourceEstadoUpdate(BaseModel):
    estado: str = Field(pattern=r"^(Activo|Inactivo)$")


@router.patch("/sources/{source_id}/estado", response_model=DataSourceResponse)
def set_source_estado(
    source_id: int,
    body: SourceEstadoUpdate,
    db: Session = Depends(get_db),
    _: UserDBModel = Depends(require_permission("sources:write")),
):
    db_source = db.query(DataSourceDBModel).filter(DataSourceDBModel.id == source_id).first()
    if not db_source:
        raise HTTPException(status_code=404, detail="source_not_found")
    db_source.estado = body.estado
    db.commit()
    db.refresh(db_source)
    return db_source


class TestConnectionRequest(BaseModel):
    formato: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=1, max_length=2048)


@router.post("/sources/test")
def test_source_connection(
    req: TestConnectionRequest,
    _: UserDBModel = Depends(require_permission("sources:read")),
):
    """Endurecido contra SSRF: esquemas allowlist, bloqueo de IPs privadas y
    puertos sensibles. Errores opacos."""
    import requests as _requests
    from sqlalchemy import create_engine

    formato = req.formato.lower()
    try:
        if "api" in formato:
            url_to_test = req.url
            if "?" not in url_to_test:
                url_to_test += "?start_date=2024-01-01&end_date=2024-01-08"
            elif "start_date" not in url_to_test:
                url_to_test += "&start_date=2024-01-01&end_date=2024-01-08"

            assert_safe_external_url(url_to_test, allow_db_schemes=False)
            res = _requests.get(url_to_test, timeout=5, allow_redirects=False)
            res.raise_for_status()
            return {"status": "ok", "message": "http_connection_ok"}

        if "base de datos" in formato or "postgre" in formato or "sql" in formato:
            assert_safe_external_url(req.url, allow_db_schemes=True)
            engine = create_engine(req.url, connect_args={"connect_timeout": 5})
            with engine.connect():
                pass
            engine.dispose()
            return {"status": "ok", "message": "db_connection_ok"}

        return {"status": "ok", "message": "format_unsupported_for_ping"}

    except HTTPException:
        raise
    except Exception:
        logger.exception("test_source_connection_failed formato=%s", formato)
        raise HTTPException(status_code=400, detail="connection_failed")


# ============================================================
# Rules
# ============================================================
def _validate_sources_exist(db: Session, rule: MappingRuleCreate) -> None:
    rows = db.query(DataSourceDBModel.nombre).filter(
        DataSourceDBModel.nombre.in_([rule.fuente_a, rule.fuente_b])
    ).all()
    existing = {n[0] for n in rows}
    if rule.fuente_a not in existing or rule.fuente_b not in existing:
        raise HTTPException(status_code=400, detail="referenced_source_not_found")


@router.get("/rules", response_model=list[MappingRuleResponse])
def get_rules(
    db: Session = Depends(get_db),
    _: UserDBModel = Depends(require_permission("rules:read")),
):
    return db.query(MappingRuleDBModel).all()


@router.post("/rules", response_model=MappingRuleResponse)
def create_rule(
    rule: MappingRuleCreate,
    db: Session = Depends(get_db),
    _: UserDBModel = Depends(require_permission("rules:write")),
):
    """Sin mass-assignment. Nace 'Inactiva'; activar requiere PATCH dedicado.
    Valida que las fuentes referenciadas existan."""
    from src.infrastructure.scheduler import add_or_update_job

    _validate_sources_exist(db, rule)
    db_rule = MappingRuleDBModel(
        nombre=rule.nombre,
        estado="Inactiva",
        fuente_a=rule.fuente_a,
        fuente_b=rule.fuente_b,
        llaves_a=rule.llaves_a,
        llaves_b=rule.llaves_b,
        tolerancia=Decimal(str(rule.tolerancia)) if not isinstance(rule.tolerancia, Decimal) else rule.tolerancia,
        cron_schedule=rule.cron_schedule,
        dias_atras_inicio=rule.dias_atras_inicio,
        hora_inicio=rule.hora_inicio,
        dias_atras_fin=rule.dias_atras_fin,
        hora_fin=rule.hora_fin,
    )
    try:
        db.add(db_rule)
        db.commit()
        db.refresh(db_rule)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="rule_name_exists")
    add_or_update_job(db_rule.id, db)
    return db_rule


@router.put("/rules/{rule_id}", response_model=MappingRuleResponse)
def update_rule(
    rule_id: int,
    rule: MappingRuleCreate,
    db: Session = Depends(get_db),
    _: UserDBModel = Depends(require_permission("rules:write")),
):
    from src.infrastructure.scheduler import add_or_update_job

    db_rule = db.query(MappingRuleDBModel).filter(MappingRuleDBModel.id == rule_id).first()
    if not db_rule:
        raise HTTPException(status_code=404, detail="rule_not_found")
    _validate_sources_exist(db, rule)
    db_rule.nombre = rule.nombre
    db_rule.fuente_a = rule.fuente_a
    db_rule.fuente_b = rule.fuente_b
    db_rule.llaves_a = rule.llaves_a
    db_rule.llaves_b = rule.llaves_b
    db_rule.tolerancia = Decimal(str(rule.tolerancia)) if not isinstance(rule.tolerancia, Decimal) else rule.tolerancia
    db_rule.cron_schedule = rule.cron_schedule
    db_rule.dias_atras_inicio = rule.dias_atras_inicio
    db_rule.hora_inicio = rule.hora_inicio
    db_rule.dias_atras_fin = rule.dias_atras_fin
    db_rule.hora_fin = rule.hora_fin
    try:
        db.commit()
        db.refresh(db_rule)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="rule_name_collision")
    add_or_update_job(db_rule.id, db)
    return db_rule


class RuleEstadoUpdate(BaseModel):
    estado: str = Field(pattern=r"^(Activa|Inactiva)$")


@router.patch("/rules/{rule_id}/estado", response_model=MappingRuleResponse)
def set_rule_estado(
    rule_id: int,
    body: RuleEstadoUpdate,
    db: Session = Depends(get_db),
    _: UserDBModel = Depends(require_permission("rules:write")),
):
    from src.infrastructure.scheduler import add_or_update_job

    db_rule = db.query(MappingRuleDBModel).filter(MappingRuleDBModel.id == rule_id).first()
    if not db_rule:
        raise HTTPException(status_code=404, detail="rule_not_found")
    db_rule.estado = body.estado
    db.commit()
    db.refresh(db_rule)
    add_or_update_job(db_rule.id, db)
    return db_rule
