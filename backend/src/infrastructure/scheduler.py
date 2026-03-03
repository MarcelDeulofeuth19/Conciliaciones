import datetime
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.orm import Session
from src.infrastructure.database import SessionLocal
from src.infrastructure.models import MappingRuleDBModel, DataSourceDBModel
from src.infrastructure.repository import PostgresResultRepository
from src.infrastructure.parsers import JsonParser, XlsxParser, ApiParser
from src.application.use_cases import ExecuteConciliationUseCase
from src.domain.entities import ConciliationConfig, DataSource
import logging

logger = logging.getLogger(__name__)

# Instancia global del scheduler
scheduler = AsyncIOScheduler()

def trigger_scheduled_conciliation(rule_id: int):
    """
    Función de background invocada por APScheduler.
    Busca la regla activa y construye la configuración necesaria
    para invocar el caso de uso y ejecutar la conciliación.
    """
    print(f"[{datetime.datetime.now()}] Iniciando conciliación programada para rule_id={rule_id}")
    db = SessionLocal()
    try:
        rule = db.query(MappingRuleDBModel).filter(MappingRuleDBModel.id == rule_id).first()
        if not rule or rule.estado != "Activa":
             print(f"Regla {rule_id} no encontrada o no está activa.")
             return
             
        source_a = db.query(DataSourceDBModel).filter(DataSourceDBModel.nombre == rule.fuente_a).first()
        source_b = db.query(DataSourceDBModel).filter(DataSourceDBModel.nombre == rule.fuente_b).first()
        
        if not source_a or not source_b:
            print(f"Faltan orígenes de datos ({rule.fuente_a} o {rule.fuente_b}) para la regla {rule_id}.")
            return
            
        # Calcular fechas dinámicas
        now = datetime.datetime.utcnow()
        try:
            h_ini, m_ini = map(int, rule.hora_inicio.split(":"))
            h_fin, m_fin = map(int, rule.hora_fin.split(":"))
        except:
            h_ini, m_ini, h_fin, m_fin = 0, 0, 23, 59
            
        date_inicio = (now - datetime.timedelta(days=rule.dias_atras_inicio)).replace(hour=h_ini, minute=m_ini, second=0, microsecond=0)
        date_fin = (now - datetime.timedelta(days=rule.dias_atras_fin)).replace(hour=h_fin, minute=m_fin, second=59, microsecond=999999)

        config = ConciliationConfig(
            nombre_cruce=f"AUTO - {rule.nombre}",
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
        
        from src.infrastructure.parsers import JsonParser, XlsxParser, ApiParser, CsvParser
        repository = PostgresResultRepository(db)
        readers = [JsonParser(), XlsxParser(), ApiParser(), CsvParser()]
        use_case = ExecuteConciliationUseCase(readers=readers, repository=repository)
        
        summary = use_case.execute(config)
        print(f"[{datetime.datetime.now()}] Conciliación programada {rule_id} finalizó con éxito: {summary.total_exitosos} exitosos.")
        
    except Exception as e:
        print(f"Error ejecutando tarea programada {rule_id}: {e}")
    finally:
        db.close()


def add_or_update_job(rule_id: int, db: Session):
    """
    Añade o actualiza un job en APScheduler para la regla correspondiente si está Activa
    y tiene un cron_schedule válido.
    """
    rule = db.query(MappingRuleDBModel).filter(MappingRuleDBModel.id == rule_id).first()
    job_id = f"rule_{rule_id}"
    
    # Remover si existe para recrearlo limpio (o si se desactivó)
    remove_job(rule_id)
        
    if rule and rule.estado == "Activa" and rule.cron_schedule:
        try:
            scheduler.add_job(
                trigger_scheduled_conciliation,
                CronTrigger.from_crontab(rule.cron_schedule),
                args=[rule_id],
                id=job_id,
                misfire_grace_time=60 # Permite hasta 60 segundos de retraso antes de descartar la ejecución
            )
            print(f"Job programado para regla {rule_id} con cron '{rule.cron_schedule}'.", flush=True)
            logger.info(f"Job programado para regla {rule_id} con cron '{rule.cron_schedule}'.")
        except Exception as e:
             print(f"Error al programar cron='{rule.cron_schedule}' para regla {rule_id}: {e}", flush=True)

def remove_job(rule_id: int):
    job_id = f"rule_{rule_id}"
    if scheduler.get_job(job_id):
        scheduler.remove_job(job_id)
        print(f"Job removido para regla {rule_id}.", flush=True)

def sync_rules_to_scheduler(db: Session):
    """
    Sincroniza todas las reglas activas de la BD al scheduler.
    Ideal para llamar durante el startup de la aplicación.
    """
    rules = db.query(MappingRuleDBModel).filter(MappingRuleDBModel.estado == "Activa").all()
    print(f"Sincronizando {len(rules)} reglas activas al scheduler...", flush=True)
    logger.info(f"Sincronizando {len(rules)} reglas activas al scheduler...")
    
    # Limpiamos jobs existentes (por si hay recargas en caliente)
    scheduler.remove_all_jobs()
    
    for rule in rules:
        if rule.cron_schedule:
            add_or_update_job(rule.id, db)
