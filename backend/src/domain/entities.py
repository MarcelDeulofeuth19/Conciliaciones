from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime

class DataRow(BaseModel):
    """Represents a row from any data source in a normalized format."""
    id_origen: str
    monto: float
    fecha: datetime
    datos_extra: Dict[str, Any] = Field(default_factory=dict)

class DataSource(BaseModel):
    """Defines a data source to be reconciled (e.g., CBS, AH)."""
    nombre: str
    formato: str # 'json', 'xlsx', etc.
    ruta_o_url: str

class ConciliationConfig(BaseModel):
    """Configuration for a specific reconciliation rule between two sources."""
    nombre_cruce: str
    fuente_a: DataSource
    fuente_b: DataSource
    campos_llave_a: List[str] # e.g., ['id_transaccion', 'monto']
    campos_llave_b: List[str] # e.g., ['tx_id', 'valor']
    tolerancia_monto: float = 0.0
    fecha_inicio: Optional[datetime] = None
    fecha_fin: Optional[datetime] = None

class ConciliationResultRow(BaseModel):
    id_origen_a: Optional[str] = None
    id_origen_b: Optional[str] = None
    estado: str # 'EXITOSO', 'FALLIDO_MONTO', 'FALTANTE_EN_B', 'FALTANTE_EN_A'
    diferencia: Optional[float] = None
    detalle: str = ""

class ConciliationSummary(BaseModel):
    nombre_cruce: str
    fecha_ejecucion: datetime
    total_registros_a: int
    total_registros_b: int
    total_exitosos: int
    total_diferencias: int
    total_faltantes_a: int = 0
    total_faltantes_b: int
    detalles: List[ConciliationResultRow] = Field(default_factory=list)

class DataSourceResponse(BaseModel):
    id: int
    nombre: str
    formato: str
    ruta_o_url: str
    estado: str

    class Config:
        orm_mode = True

class DataSourceCreate(BaseModel):
    nombre: str
    formato: str
    ruta_o_url: str
    estado: str = "Activo"

class MappingRuleResponse(BaseModel):
    id: int
    nombre: str
    estado: str
    fuente_a: str
    fuente_b: str
    llaves_a: str
    llaves_b: str
    tolerancia: float
    cron_schedule: str
    dias_atras_inicio: int
    hora_inicio: str
    dias_atras_fin: int
    hora_fin: str

    class Config:
        orm_mode = True

class MappingRuleCreate(BaseModel):
    nombre: str
    estado: str = "Activa"
    fuente_a: str
    fuente_b: str
    llaves_a: str
    llaves_b: str
    tolerancia: float
    cron_schedule: str
    dias_atras_inicio: int = 0
    hora_inicio: str = "00:00"
    dias_atras_fin: int = 0
    hora_fin: str = "23:59"
