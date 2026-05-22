from fastapi import APIRouter, Depends, BackgroundTasks, HTTPException, UploadFile, File, Query
from sqlalchemy.orm import Session
from sqlalchemy import or_, and_, func
from pydantic import BaseModel
from typing import Optional
import os
import shutil
import json
import datetime

from src.infrastructure.database import get_db, SessionLocal, settings
from src.infrastructure.repository import PostgresResultRepository
from src.infrastructure.parsers import JsonParser, XlsxParser, ApiParser, CsvParser
from src.infrastructure.models import (
    ConciliationResultDBModel, DataSourceDBModel, MappingRuleDBModel
)
from src.infrastructure.auth.dependencies import require_permission
from src.infrastructure.auth.models import UserDBModel
from src.application.use_cases import ExecuteConciliationUseCase
from src.domain.entities import (
    ConciliationConfig, ConciliationSummary, DataSourceResponse, DataSourceCreate,
    MappingRuleResponse, MappingRuleCreate, DataSource
)

router = APIRouter(prefix="/api/v1/conciliation", tags=["Conciliation"])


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
    """Ejecuta una conciliacion MANUAL e INMEDIATA basada en la configuracion en el body."""
    return use_case.execute(config)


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
    """Ejecuta una conciliacion MANUAL pero basada en una Regla guardada en BD."""
    rule = db.query(MappingRuleDBModel).filter(MappingRuleDBModel.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")

    source_a = db.query(DataSourceDBModel).filter(DataSourceDBModel.nombre == rule.fuente_a).first()
    source_b = db.query(DataSourceDBModel).filter(DataSourceDBModel.nombre == rule.fuente_b).first()
    if not source_a or not source_b:
        raise HTTPException(status_code=400, detail="Data Sources associated with this rule lack valid configurations.")

    if start_date and end_date:
        try:
            date_inicio = datetime.datetime.fromisoformat(start_date.replace("Z", "+00:00"))
            date_fin = datetime.datetime.fromisoformat(end_date.replace("Z", "+00:00"))
        except ValueError:
            raise HTTPException(status_code=400, detail="Formato de fecha invalido.")
    else:
        now = datetime.datetime.utcnow()
        try:
            h_ini, m_ini = map(int, rule.hora_inicio.split(":"))
            h_fin, m_fin = map(int, rule.hora_fin.split(":"))
        except Exception:
            h_ini, m_ini, h_fin, m_fin = 0, 0, 23, 59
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
        return {"message": "Ejecucion finalizada con exito", "status": "ok", "summary": summary.dict()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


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
        cruces_list = [c.strip() for c in cruce.split(",")]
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
        raise HTTPException(status_code=404, detail="Execution not found")

    detalles_list = []
    if getattr(result, "detalles", None):
        try:
            detalles_list = json.loads(result.detalles)
        except Exception:
            pass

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
    """Sube un archivo transaccional y retorna la ruta local."""
    upload_dir = settings.UPLOAD_DIR
    os.makedirs(upload_dir, exist_ok=True)
    timestamp = datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    file_path = os.path.join(upload_dir, f"{timestamp}_{file.filename}")
    with open(file_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
    return {"status": "ok", "message": "File uploaded successfully", "path": file_path}


@router.post("/sources", response_model=DataSourceResponse)
def create_source(
    source: DataSourceCreate,
    db: Session = Depends(get_db),
    _: UserDBModel = Depends(require_permission("sources:write")),
):
    db_source = DataSourceDBModel(**source.dict())
    db.add(db_source)
    db.commit()
    db.refresh(db_source)
    return db_source


@router.put("/sources/{source_id}", response_model=DataSourceResponse)
def update_source(
    source_id: int, source: DataSourceCreate,
    db: Session = Depends(get_db),
    _: UserDBModel = Depends(require_permission("sources:write")),
):
    db_source = db.query(DataSourceDBModel).filter(DataSourceDBModel.id == source_id).first()
    if not db_source:
        raise HTTPException(status_code=404, detail="Source not found")
    for key, value in source.dict().items():
        setattr(db_source, key, value)
    db.commit()
    db.refresh(db_source)
    return db_source


class TestConnectionRequest(BaseModel):
    formato: str
    url: str


@router.post("/sources/test")
def test_source_connection(
    req: TestConnectionRequest,
    _: UserDBModel = Depends(require_permission("sources:read")),
):
    import requests
    from sqlalchemy import create_engine

    try:
        formato = req.formato.lower()
        if "api" in formato:
            url_to_test = req.url
            if "?" not in url_to_test:
                url_to_test += "?start_date=2024-01-01&end_date=2024-01-08"
            else:
                if "start_date" not in url_to_test:
                    url_to_test += "&start_date=2024-01-01&end_date=2024-01-08"
            res = requests.get(url_to_test, timeout=5)
            res.raise_for_status()
            return {"status": "ok", "message": "Conexion HTTP exitosa"}
        elif "base de datos" in formato or "postgre" in formato or "sql" in formato:
            engine = create_engine(req.url, connect_args={"connect_timeout": 5})
            with engine.connect():
                pass
            return {"status": "ok", "message": "Conexion a BD exitosa"}
        else:
            return {"status": "ok", "message": f"Formato '{req.formato}' no requiere validacion activa."}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Fallo la conexion: {str(e)}")


# ============================================================
# Rules
# ============================================================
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
    from src.infrastructure.scheduler import add_or_update_job
    db_rule = MappingRuleDBModel(**rule.dict())
    db.add(db_rule)
    db.commit()
    db.refresh(db_rule)
    add_or_update_job(db_rule.id, db)
    return db_rule


@router.put("/rules/{rule_id}", response_model=MappingRuleResponse)
def update_rule(
    rule_id: int, rule: MappingRuleCreate,
    db: Session = Depends(get_db),
    _: UserDBModel = Depends(require_permission("rules:write")),
):
    from src.infrastructure.scheduler import add_or_update_job
    db_rule = db.query(MappingRuleDBModel).filter(MappingRuleDBModel.id == rule_id).first()
    if not db_rule:
        raise HTTPException(status_code=404, detail="Rule not found")
    for key, value in rule.dict().items():
        setattr(db_rule, key, value)
    db.commit()
    db.refresh(db_rule)
    add_or_update_job(db_rule.id, db)
    return db_rule
