"""add cached_internal_payments + refresh log tables

Revision ID: f5a6b7c8d9e0
Revises: e1f2g3h4i5j6
Create Date: 2026-05-23 17:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f5a6b7c8d9e0'
down_revision: Union[str, Sequence[str], None] = 'e1f2g3h4i5j6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cached_internal_payments',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('source', sa.String(length=16), nullable=False),
        sa.Column('pago_id', sa.String(length=64), nullable=False),
        sa.Column('contrato', sa.String(length=64), nullable=True),
        sa.Column('cus', sa.String(length=64), nullable=True),
        sa.Column('referencia_pago', sa.String(length=128), nullable=True),
        sa.Column('nro_documento', sa.String(length=64), nullable=True),
        sa.Column('valor', sa.Numeric(18, 2), nullable=True),
        sa.Column('fecha_pago', sa.DateTime(), nullable=False),
        sa.Column('tipo_pago', sa.String(length=64), nullable=True),
        sa.Column('fuente_recaudo', sa.String(length=64), nullable=True),
        sa.Column('estado_antes_pago', sa.String(length=64), nullable=True),
        sa.Column('extra_json', sa.Text(), nullable=True),
        sa.Column('fetched_at', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
        sa.UniqueConstraint('source', 'pago_id', name='uq_cached_internal_payments_source_pago_id'),
    )
    op.create_index('ix_cached_internal_payments_id', 'cached_internal_payments', ['id'])
    op.create_index('ix_cached_internal_payments_source', 'cached_internal_payments', ['source'])
    op.create_index('ix_cached_internal_payments_cus', 'cached_internal_payments', ['cus'])
    op.create_index('ix_cached_internal_payments_nro_documento', 'cached_internal_payments', ['nro_documento'])
    op.create_index('ix_cached_internal_payments_fecha_pago', 'cached_internal_payments', ['fecha_pago'])
    op.create_index('ix_cached_internal_payments_source_fecha', 'cached_internal_payments', ['source', 'fecha_pago'])

    op.create_table(
        'cached_internal_payments_refresh',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('started_at', sa.DateTime(), nullable=False, server_default=sa.text('now()')),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.Column('desde', sa.DateTime(), nullable=False),
        sa.Column('hasta', sa.DateTime(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False, server_default='RUNNING'),
        sa.Column('rows_phone', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('rows_twist1', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('rows_tw2', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('rows_purged', sa.Integer(), nullable=True, server_default='0'),
        sa.Column('error_phone_tw1', sa.Text(), nullable=True),
        sa.Column('error_tw2', sa.Text(), nullable=True),
        sa.Column('triggered_by', sa.String(length=255), nullable=True),
    )
    op.create_index('ix_cached_internal_payments_refresh_id', 'cached_internal_payments_refresh', ['id'])


def downgrade() -> None:
    op.drop_index('ix_cached_internal_payments_refresh_id', table_name='cached_internal_payments_refresh')
    op.drop_table('cached_internal_payments_refresh')
    op.drop_index('ix_cached_internal_payments_source_fecha', table_name='cached_internal_payments')
    op.drop_index('ix_cached_internal_payments_fecha_pago', table_name='cached_internal_payments')
    op.drop_index('ix_cached_internal_payments_nro_documento', table_name='cached_internal_payments')
    op.drop_index('ix_cached_internal_payments_cus', table_name='cached_internal_payments')
    op.drop_index('ix_cached_internal_payments_source', table_name='cached_internal_payments')
    op.drop_index('ix_cached_internal_payments_id', table_name='cached_internal_payments')
    op.drop_table('cached_internal_payments')
