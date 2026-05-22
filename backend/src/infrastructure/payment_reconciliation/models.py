from sqlalchemy import Column, Integer, String, DateTime, Float, ForeignKey, LargeBinary, Text, Boolean
from sqlalchemy.orm import relationship
from datetime import datetime

from src.infrastructure.database import Base


class PaymentReconciliationRunDBModel(Base):
    """Una corrida de conciliacion de pagos: parametros, KPIs y archivo Excel resultante."""
    __tablename__ = "payment_reconciliation_runs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    user_email = Column(String(255), nullable=True)

    fecha_inicio = Column(DateTime, nullable=False)
    fecha_fin = Column(DateTime, nullable=False)
    status = Column(String(32), nullable=False, default="QUEUED")  # QUEUED | RUNNING | OK | ERROR
    error_message = Column(Text, nullable=True)

    # Hash deterministico del input (sha256 de fechas + 3 archivos).
    # Permite detectar runs duplicados y servir cache.
    input_hash = Column(String(64), nullable=True, index=True)
    served_from_cache_of = Column(Integer, nullable=True)  # si fue servido por cache, id del run original

    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    duracion_seg = Column(Float, default=0.0)

    # Conteos / KPIs (rapidos de consultar)
    total_corresponsales = Column(Integer, default=0)
    total_conciliados = Column(Integer, default=0)
    total_multiples = Column(Integer, default=0)
    total_no_concilia = Column(Integer, default=0)
    valor_total = Column(Float, default=0.0)
    valor_conciliado = Column(Float, default=0.0)
    diferencia_internas_vs_corresp = Column(Float, default=0.0)

    # Excel comprimido en bytea/largebinary
    excel_bytes = Column(LargeBinary, nullable=True)
    excel_filename = Column(String(255), nullable=True)

    # Resumen serializado (JSON) para drill-down rapido en UI
    kpis_json = Column(Text, nullable=True)

    notified_email = Column(Boolean, default=False)

    # Avisos no fatales (ej: "PDS no configurado, TW 2.0 se proceso vacio")
    # Lista de strings serializada como JSON.
    warnings_json = Column(Text, nullable=True)

    items = relationship(
        "PaymentReconciliationItemDBModel",
        back_populates="run",
        cascade="all, delete-orphan",
    )


class PaymentReconciliationItemDBModel(Base):
    """Una fila de detalle: cada pago o no-conciliado del run."""
    __tablename__ = "payment_reconciliation_items"

    id = Column(Integer, primary_key=True, index=True)
    run_id = Column(Integer, ForeignKey("payment_reconciliation_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    origen = Column(String(64), nullable=False, index=True)   # PSE | EFECTY | 92380 | PHONE | TWIST1 | TW2
    estado = Column(String(32), nullable=False, index=True)   # Conciliado | Multiples | No concilia
    fila_origen = Column(Integer, nullable=True)
    cus = Column(String(64), nullable=True)
    cedula = Column(String(64), nullable=True, index=True)
    valor = Column(Float, default=0.0)
    fecha = Column(String(32), nullable=True)
    contrato_recup = Column(String(64), nullable=True)
    metodo_match = Column(String(32), nullable=True)
    fuente_recaudo = Column(String(64), nullable=True)
    diagnostico = Column(Text, nullable=True)
    accion = Column(Text, nullable=True)

    run = relationship("PaymentReconciliationRunDBModel", back_populates="items")
