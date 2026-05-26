"""money: Float -> Numeric(18,2) en columnas monetarias

Revision ID: e1f2g3h4i5j6
Revises: d4e5f6a7b8c9
Create Date: 2026-05-23 14:50:00.000000

Storage exacto para todas las columnas monetarias:
- raw_data.monto
- mapping_rules.tolerancia
- payment_reconciliation_runs.{valor_total, valor_conciliado, diferencia_internas_vs_corresp, duracion_seg}
- payment_reconciliation_items.valor

Usa USING ROUND(col::numeric, 2) para cast seguro desde Float ya almacenado.
NOTA: el motor (engine.py) sigue haciendo aritmetica en float internamente;
este cambio asegura que el STORAGE es exacto y no acumula error binario.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "e1f2g3h4i5j6"
down_revision: Union[str, Sequence[str], None] = "d4e5f6a7b8c9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_MONEY_COLS = [
    ("raw_data", "monto", "NUMERIC(18,2)"),
    ("mapping_rules", "tolerancia", "NUMERIC(18,4)"),
    ("payment_reconciliation_runs", "valor_total", "NUMERIC(18,2)"),
    ("payment_reconciliation_runs", "valor_conciliado", "NUMERIC(18,2)"),
    ("payment_reconciliation_runs", "diferencia_internas_vs_corresp", "NUMERIC(18,2)"),
    ("payment_reconciliation_items", "valor", "NUMERIC(18,2)"),
]


def upgrade() -> None:
    for table, col, type_ in _MONEY_COLS:
        # USING ROUND(...::numeric, scale) es seguro contra valores Float existentes
        scale = int(type_.split(",")[1].rstrip(")"))
        op.execute(
            f"ALTER TABLE {table} "
            f"ALTER COLUMN {col} TYPE {type_} USING ROUND({col}::numeric, {scale})"
        )


def downgrade() -> None:
    # Revertir a DOUBLE PRECISION (Float). Es destructivo en precisión pero
    # restaura el tipo original para rollback.
    for table, col, _ in _MONEY_COLS:
        op.execute(
            f"ALTER TABLE {table} "
            f"ALTER COLUMN {col} TYPE DOUBLE PRECISION USING {col}::double precision"
        )
