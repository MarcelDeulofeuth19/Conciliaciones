from sqlalchemy import Column, Integer, String, DateTime, Float, ForeignKey, LargeBinary, Numeric, Text, Boolean, UniqueConstraint, Index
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
    valor_total = Column(Numeric(18, 2), default=0)
    valor_conciliado = Column(Numeric(18, 2), default=0)
    diferencia_internas_vs_corresp = Column(Numeric(18, 2), default=0)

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
    valor = Column(Numeric(18, 2), default=0)
    fecha = Column(String(32), nullable=True)
    contrato_recup = Column(String(64), nullable=True)
    metodo_match = Column(String(32), nullable=True)
    fuente_recaudo = Column(String(64), nullable=True)
    diagnostico = Column(Text, nullable=True)
    accion = Column(Text, nullable=True)

    run = relationship("PaymentReconciliationRunDBModel", back_populates="items")


class CachedInternalPaymentDBModel(Base):
    """
    Cache local de pagos internos (PHONE / TWIST1 / TW2) extraidos diariamente
    de MySQL alocreditprod y Postgres PDS. Alimentado por el job de las 5am
    (America/Bogota). Idempotente: (source, pago_id) es unico.
    Permite que las conciliaciones manuales no esperen a las BD externas.
    """
    __tablename__ = "cached_internal_payments"

    id = Column(Integer, primary_key=True, index=True)
    source = Column(String(16), nullable=False, index=True)  # PHONE | TWIST1 | TW2
    pago_id = Column(String(64), nullable=False)             # id externo en la BD origen

    # Columnas comunes que el motor consume
    contrato = Column(String(64), nullable=True)
    cus = Column(String(64), nullable=True, index=True)
    referencia_pago = Column(String(128), nullable=True)
    nro_documento = Column(String(64), nullable=True, index=True)
    valor = Column(Numeric(18, 2), default=0)
    fecha_pago = Column(DateTime, nullable=False, index=True)

    # Metadatos textuales
    tipo_pago = Column(String(64), nullable=True)
    fuente_recaudo = Column(String(64), nullable=True)
    estado_antes_pago = Column(String(64), nullable=True)
    extra_json = Column(Text, nullable=True)  # campos varios serializados (ingresado_por, tipo_introduccion_pago, etc.)

    # Trazabilidad del refresh
    fetched_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        UniqueConstraint("source", "pago_id", name="uq_cached_internal_payments_source_pago_id"),
        Index("ix_cached_internal_payments_source_fecha", "source", "fecha_pago"),
    )


class CachedInternalPaymentsRefreshDBModel(Base):
    """Registro de cada corrida del refresh diario. Permite ver health/status."""
    __tablename__ = "cached_internal_payments_refresh"

    id = Column(Integer, primary_key=True, index=True)
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    finished_at = Column(DateTime, nullable=True)
    desde = Column(DateTime, nullable=False)
    hasta = Column(DateTime, nullable=False)

    status = Column(String(16), nullable=False, default="RUNNING")  # RUNNING | OK | PARTIAL | ERROR

    rows_phone = Column(Integer, default=0)
    rows_twist1 = Column(Integer, default=0)
    rows_tw2 = Column(Integer, default=0)
    rows_purged = Column(Integer, default=0)

    error_phone_tw1 = Column(Text, nullable=True)
    error_tw2 = Column(Text, nullable=True)

    triggered_by = Column(String(255), nullable=True)  # 'scheduler' | email del usuario que dispato manual
