from typing import List, Optional, Tuple
from sqlalchemy.orm import Session

from src.infrastructure.payment_reconciliation.models import (
    PaymentReconciliationRunDBModel, PaymentReconciliationItemDBModel
)


class PaymentReconciliationRunRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(self, **fields) -> PaymentReconciliationRunDBModel:
        run = PaymentReconciliationRunDBModel(**fields)
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)
        return run

    def get(self, run_id: int) -> Optional[PaymentReconciliationRunDBModel]:
        return self.db.query(PaymentReconciliationRunDBModel).filter(
            PaymentReconciliationRunDBModel.id == run_id
        ).first()

    def find_cached_ok(self, input_hash: str) -> Optional[PaymentReconciliationRunDBModel]:
        """Devuelve el run OK mas reciente con ese hash de input (o None)."""
        return (
            self.db.query(PaymentReconciliationRunDBModel)
            .filter(
                PaymentReconciliationRunDBModel.input_hash == input_hash,
                PaymentReconciliationRunDBModel.status == "OK",
            )
            .order_by(PaymentReconciliationRunDBModel.finished_at.desc())
            .first()
        )

    def find_inflight(self, input_hash: str) -> Optional[PaymentReconciliationRunDBModel]:
        """Devuelve el run mas reciente con ese hash que esta QUEUED o RUNNING.
        Sirve para deduplicar dobles-submits: si ya hay uno en vuelo con el mismo
        input, no encolamos otro."""
        return (
            self.db.query(PaymentReconciliationRunDBModel)
            .filter(
                PaymentReconciliationRunDBModel.input_hash == input_hash,
                PaymentReconciliationRunDBModel.status.in_(["QUEUED", "RUNNING"]),
            )
            .order_by(PaymentReconciliationRunDBModel.started_at.desc())
            .first()
        )

    def list_for_period(self, fecha_inicio, fecha_fin):
        """Todos los runs OK que cubren un periodo (overlap)."""
        return (
            self.db.query(PaymentReconciliationRunDBModel)
            .filter(
                PaymentReconciliationRunDBModel.status == "OK",
                PaymentReconciliationRunDBModel.fecha_inicio <= fecha_fin,
                PaymentReconciliationRunDBModel.fecha_fin >= fecha_inicio,
            )
            .order_by(PaymentReconciliationRunDBModel.finished_at.desc())
            .all()
        )

    def update(self, run: PaymentReconciliationRunDBModel) -> PaymentReconciliationRunDBModel:
        self.db.commit()
        self.db.refresh(run)
        return run

    def list(self, *, skip: int = 0, limit: int = 50) -> Tuple[List[PaymentReconciliationRunDBModel], int]:
        q = self.db.query(PaymentReconciliationRunDBModel).order_by(
            PaymentReconciliationRunDBModel.started_at.desc()
        )
        total = q.count()
        items = q.offset(skip).limit(limit).all()
        return items, total

    def add_items(self, items: List[PaymentReconciliationItemDBModel]) -> None:
        self.db.bulk_save_objects(items)
        self.db.commit()

    def items_for_run(
        self, run_id: int, *, estado: Optional[str] = None, origen: Optional[str] = None,
        skip: int = 0, limit: int = 200,
    ) -> Tuple[List[PaymentReconciliationItemDBModel], int]:
        q = self.db.query(PaymentReconciliationItemDBModel).filter(
            PaymentReconciliationItemDBModel.run_id == run_id
        )
        if estado:
            q = q.filter(PaymentReconciliationItemDBModel.estado == estado)
        if origen:
            q = q.filter(PaymentReconciliationItemDBModel.origen == origen)
        total = q.count()
        items = q.offset(skip).limit(limit).all()
        return items, total
