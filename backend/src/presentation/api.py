from fastapi import APIRouter, Depends, BackgroundTasks
from sqlalchemy.orm import Session
from src.infrastructure.database import get_db, SessionLocal
from src.infrastructure.repository import PostgresResultRepository
from src.infrastructure.parsers import JsonParser, XlsxParser, ApiParser
from src.application.use_cases import ExecuteConciliationUseCase
from src.domain.entities import ConciliationConfig, ConciliationSummary, DataSourceResponse, DataSourceCreate, MappingRuleResponse, MappingRuleCreate
import datetime

router = APIRouter(prefix="/api/v1/conciliation", tags=["Conciliation"])

def get_execute_use_case(db: Session = Depends(get_db)):
    repository = PostgresResultRepository(db)
    readers = [JsonParser(), XlsxParser(), ApiParser()]
    return ExecuteConciliationUseCase(readers=readers, repository=repository)

@router.post("/execute", response_model=ConciliationSummary)
def execute_conciliation_manual(config: ConciliationConfig, use_case: ExecuteConciliationUseCase = Depends(get_execute_use_case)):
    """Ejecuta una conciliación MANUAL e INMEDIATA basada en la configuración en el body (Para emergencias o pruebas)."""
    summary = use_case.execute(config)
    return summary

from pydantic import BaseModel
class ExecuteRuleResponse(BaseModel):
    message: str
    status: str

@router.post("/execute/{rule_id}")
def execute_rule_by_id(rule_id: int, start_date: str = None, end_date: str = None, db: Session = Depends(get_db)):
    """Ejecuta una conciliación MANUAL pero basada en una Regla guardada en BD."""
    from src.infrastructure.models import MappingRuleDBModel, DataSourceDBModel
    from fastapi import HTTPException
    from datetime import datetime, timedelta
    
    rule = db.query(MappingRuleDBModel).filter(MappingRuleDBModel.id == rule_id).first()
    if not rule:
        raise HTTPException(status_code=404, detail="Rule not found")
        
    source_a = db.query(DataSourceDBModel).filter(DataSourceDBModel.nombre == rule.fuente_a).first()
    source_b = db.query(DataSourceDBModel).filter(DataSourceDBModel.nombre == rule.fuente_b).first()
    
    if not source_a or not source_b:
        raise HTTPException(status_code=400, detail="Data Sources associated with this rule lack valid configurations.")
        
    # Calcular fechas exactas
    if start_date and end_date:
        try:
            date_inicio = datetime.fromisoformat(start_date.replace("Z", "+00:00"))
            date_fin = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
        except ValueError:
             raise HTTPException(status_code=400, detail="Formato de fecha inválido.")
    else:
        now = datetime.utcnow()
        try:
            h_ini, m_ini = map(int, rule.hora_inicio.split(":"))
            h_fin, m_fin = map(int, rule.hora_fin.split(":"))
        except:
            h_ini, m_ini, h_fin, m_fin = 0, 0, 23, 59
            
        date_inicio = (now - timedelta(days=rule.dias_atras_inicio)).replace(hour=h_ini, minute=m_ini, second=0, microsecond=0)
        date_fin = (now - timedelta(days=rule.dias_atras_fin)).replace(hour=h_fin, minute=m_fin, second=59, microsecond=999999)

    repository = PostgresResultRepository(db)
    readers = [JsonParser(), XlsxParser(), ApiParser()]
    use_case = ExecuteConciliationUseCase(readers=readers, repository=repository)
    
    from src.domain.entities import ConciliationConfig, DataSource
    config = ConciliationConfig(
        nombre_cruce=f"MANUAL - {rule.nombre}",
        fuente_a=DataSource(
            nombre=source_a.nombre,
            formato=source_a.formato.split(" ")[0].lower(),
            ruta_o_url=source_a.ruta_o_url
        ),
        fuente_b=DataSource(
            nombre=source_b.nombre,
            formato=source_b.formato.split(" ")[0].lower(),
            ruta_o_url=source_b.ruta_o_url
        ),
        campos_llave_a=[k.strip() for k in rule.llaves_a.split(",")],
        campos_llave_b=[k.strip() for k in rule.llaves_b.split(",")],
        tolerancia_monto=rule.tolerancia,
        fecha_inicio=date_inicio,
        fecha_fin=date_fin
    )
    
    try:
        summary = use_case.execute(config)
        return {"message": "Ejecución finalizada con éxito", "status": "ok", "summary": summary.dict()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.get("/history", response_model=list[dict])
def get_conciliation_history(db: Session = Depends(get_db)):
    """Obtiene el historial de las últimas ejecuciones."""
    from src.infrastructure.models import ConciliationResultDBModel
    results = db.query(ConciliationResultDBModel).order_by(ConciliationResultDBModel.fecha_ejecucion.desc()).limit(10).all()
    history = []
    for r in results:
        history.append({
            "id": r.id,
            "nombre_cruce": r.nombre_cruce,
            "fecha_ejecucion": r.fecha_ejecucion,
            "total_registros_a": r.total_registros_a,
            "total_registros_b": r.total_registros_b,
            "total_exitosos": r.total_exitosos,
            "total_diferencias": r.total_diferencias,
            "total_faltantes_a": r.total_faltantes_a,
            "total_faltantes_b": r.total_faltantes_b
        })
    return history

@router.get("/history/{execution_id}")
def get_conciliation_history_detail(execution_id: int, db: Session = Depends(get_db)):
    from src.infrastructure.models import ConciliationResultDBModel
    from fastapi import HTTPException
    import json
    
    result = db.query(ConciliationResultDBModel).filter(ConciliationResultDBModel.id == execution_id).first()
    if not result:
        raise HTTPException(status_code=404, detail="Execution not found")
        
    detalles_list = []
    if getattr(result, 'detalles', None):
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
        "detalles": detalles_list
    }

@router.get("/sources", response_model=list[DataSourceResponse])
def get_sources(db: Session = Depends(get_db)):
    from src.infrastructure.models import DataSourceDBModel
    return db.query(DataSourceDBModel).all()

@router.post("/sources", response_model=DataSourceResponse)
def create_source(source: DataSourceCreate, db: Session = Depends(get_db)):
    from src.infrastructure.models import DataSourceDBModel
    db_source = DataSourceDBModel(**source.dict())
    db.add(db_source)
    db.commit()
    db.refresh(db_source)
    return db_source

@router.put("/sources/{source_id}", response_model=DataSourceResponse)
def update_source(source_id: int, source: DataSourceCreate, db: Session = Depends(get_db)):
    from src.infrastructure.models import DataSourceDBModel
    db_source = db.query(DataSourceDBModel).filter(DataSourceDBModel.id == source_id).first()
    if not db_source:
        from fastapi import HTTPException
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
def test_source_connection(req: TestConnectionRequest):
    import requests
    from sqlalchemy import create_engine
    from fastapi import HTTPException
    
    try:
        formato = req.formato.lower()
        if "api" in formato:
            url_to_test = req.url
            if "?" not in url_to_test:
                url_to_test += "?start_date=2024-01-01T00:00:00Z&end_date=2024-01-01T23:59:59Z"
            else:
                if "start_date" not in url_to_test:
                    url_to_test += "&start_date=2024-01-01T00:00:00Z&end_date=2024-01-01T23:59:59Z"
                    
            res = requests.get(url_to_test, timeout=5)
            res.raise_for_status()
            return {"status": "ok", "message": "Conexión HTTP exitosa"}
        elif "base de datos" in formato or "postgre" in formato or "sql" in formato:
            engine = create_engine(req.url, connect_args={'connect_timeout': 5})
            with engine.connect():
                pass
            return {"status": "ok", "message": "Conexión a BD exitosa"}
        else:
             return {"status": "ok", "message": f"Formato '{req.formato}' no requiere validación activa o no está soportado para ping automático."}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Falló la conexión: {str(e)}")

@router.get("/rules", response_model=list[MappingRuleResponse])
def get_rules(db: Session = Depends(get_db)):
    from src.infrastructure.models import MappingRuleDBModel
    return db.query(MappingRuleDBModel).all()

@router.post("/rules", response_model=MappingRuleResponse)
def create_rule(rule: MappingRuleCreate, db: Session = Depends(get_db)):
    from src.infrastructure.models import MappingRuleDBModel
    db_rule = MappingRuleDBModel(**rule.dict())
    db.add(db_rule)
    db.commit()
    db.refresh(db_rule)
    return db_rule

@router.put("/rules/{rule_id}", response_model=MappingRuleResponse)
def update_rule(rule_id: int, rule: MappingRuleCreate, db: Session = Depends(get_db)):
    from src.infrastructure.models import MappingRuleDBModel
    db_rule = db.query(MappingRuleDBModel).filter(MappingRuleDBModel.id == rule_id).first()
    if not db_rule:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Rule not found")
    for key, value in rule.dict().items():
        setattr(db_rule, key, value)
    db.commit()
    db.refresh(db_rule)
    return db_rule

def trigger_scheduled_conciliation(config_id: str):
    """Función de background invocada por APScheduler cuando toca el Cron."""
    print(f"[{datetime.datetime.now()}] Iniciando conciliación programada para config_id={config_id}")
    # Nota: Aquí en una BD real, buscarías la `config` por id
    db = SessionLocal()
    try:
        repository = PostgresResultRepository(db)
        readers = [JsonParser(), XlsxParser(), ApiParser()]
        use_case = ExecuteConciliationUseCase(readers=readers, repository=repository)
        
        # Simulación de cargar config (mock para el MVP)
        # config = load_config_from_db(config_id, db)
        pass
    except Exception as e:
        print(f"Error ejecutando tarea programada: {e}")
    finally:
        db.close()

