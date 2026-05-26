from sqlalchemy import Column, Integer, String, DateTime, Float, ForeignKey, Numeric
from sqlalchemy.orm import relationship
from src.infrastructure.database import Base

class ConciliationResultDBModel(Base):
    __tablename__ = "conciliation_results"

    id = Column(Integer, primary_key=True, index=True)
    nombre_cruce = Column(String, index=True)
    fecha_ejecucion = Column(DateTime)
    total_registros_a = Column(Integer)
    total_registros_b = Column(Integer)
    total_exitosos = Column(Integer)
    total_diferencias = Column(Integer)
    total_faltantes_a = Column(Integer)
    total_faltantes_b = Column(Integer)
    detalles = Column(String, default="[]")

class RawDataDBModel(Base):
    """Stores the raw data extracted from sources (JSON/XLSX/API) for audit and reconciliation."""
    __tablename__ = "raw_data"

    id = Column(Integer, primary_key=True, index=True)
    fuente = Column(String, index=True) # e.g., 'CBS', 'AH'
    fecha_extraccion = Column(DateTime, index=True)
    id_origen = Column(String, index=True)
    monto = Column(Numeric(18, 2))
    fecha_transaccion = Column(DateTime)
    datos_completos = Column(String) # JSON string with all extra data
    estado_conciliacion = Column(String, default="PENDIENTE") # PENDIENTE, CONCILIADO, ERROR
    conciliation_result_id = Column(Integer, ForeignKey("conciliation_results.id"), nullable=True)
    
    # Relationship to result
    # result = relationship("ConciliationResultDBModel", backref="raw_data")

class DataSourceDBModel(Base):
    __tablename__ = "data_sources"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String, index=True, unique=True)
    formato = Column(String)  # api, db, csv, etc.
    ruta_o_url = Column(String)
    estado = Column(String, default="Activo")

class MappingRuleDBModel(Base):
    __tablename__ = "mapping_rules"

    id = Column(Integer, primary_key=True, index=True)
    nombre = Column(String, index=True, unique=True)
    estado = Column(String, default="Activo")
    fuente_a = Column(String)
    fuente_b = Column(String)
    llaves_a = Column(String)  # comma separated
    llaves_b = Column(String)  # comma separated
    tolerancia = Column(Numeric(18, 4), default=0)
    cron_schedule = Column(String, nullable=True)
    dias_atras_inicio = Column(Integer, default=0)
    hora_inicio = Column(String, default="00:00")
    dias_atras_fin = Column(Integer, default=0)
    hora_fin = Column(String, default="23:59")
