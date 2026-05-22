"""
Entidades del dominio de Conciliacion de Pagos.
"""

from dataclasses import dataclass, field
from datetime import datetime, date
from enum import Enum
from typing import List, Optional


# ============================================================
# Estados — los emojis vienen del macro original (ChrW)
# ============================================================
CONCILIADO_LABEL = "✅ Conciliado"   # checkmark verde
MULTIPLES_LABEL = "⚠ Multiples"     # warning amarillo
NO_CONCILIA_LABEL = "❌ No concilia"  # cruz roja


class FuenteCorresponsal(str, Enum):
    PSE = "PSE"
    EFECTY = "EFECTY"
    BANCOLOMBIA_92380 = "92380"


class FuenteInterna(str, Enum):
    PHONE = "PHONE"        # Pagos phone  BO (97)
    TWIST_1 = "TWIST1"     # Pagos twist  1
    TW_2 = "TW2"           # Pagos Twist 2  BO (5)


class EstadoConciliacion(str, Enum):
    CONCILIADO = "Conciliado"
    MULTIPLES = "Multiples"
    NO_CONCILIA = "No concilia"


class MetodoMatch(str, Enum):
    CUS = "CUS"
    CED_VAL_FECHA = "Ced+Val+Fecha"
    VAL_FECHA = "Val+Fecha"
    AMBIGUO_CVF = "Ambiguo CVF"
    AMBIGUO_VF = "Ambiguo VF"
    NONE = "-"


# ============================================================
# DTOs de salida
# ============================================================
@dataclass
class NoConciliadoItem:
    origen: str
    fila: int
    cus: Optional[str]
    cedula: Optional[str]
    valor: float
    fecha: str
    fuente_recaudo: str
    diagnostico: str
    accion: str


@dataclass
class ResumenProveedor:
    proveedor: str
    total: int
    conciliados: int
    multiples: int
    no_concilia: int
    pct_conciliado: float
    valor_total: float
    valor_conciliado: float
    valor_multiples: float
    valor_no_concilia: float


@dataclass
class ResumenInterna:
    base: str
    valor_total: float
    valor_conciliado: float
    valor_multiples: float
    valor_no_concilia: float
    pct_conciliado: float


@dataclass
class KPIs:
    fecha_inicio: datetime
    fecha_fin: datetime
    proveedores: List[ResumenProveedor] = field(default_factory=list)
    internas: List[ResumenInterna] = field(default_factory=list)
    no_conciliados: List[NoConciliadoItem] = field(default_factory=list)
    diferencia_internas_vs_corresponsales: float = 0.0
    duracion_segundos: float = 0.0


@dataclass
class RunRequest:
    fecha_inicio: datetime
    fecha_fin: datetime
    # paths absolutos a los archivos cargados por el usuario
    archivo_pse: str
    archivo_efecty: str
    archivo_92380: str
    notify_email_to: Optional[List[str]] = None
