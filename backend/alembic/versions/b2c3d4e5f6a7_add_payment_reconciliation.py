"""add payment_reconciliation tables

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-05-22 12:30:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b2c3d4e5f6a7'
down_revision: Union[str, Sequence[str], None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'payment_reconciliation_runs',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('user_email', sa.String(length=255), nullable=True),
        sa.Column('fecha_inicio', sa.DateTime(), nullable=False),
        sa.Column('fecha_fin', sa.DateTime(), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False, server_default='QUEUED'),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.Column('duracion_seg', sa.Float(), server_default='0'),
        sa.Column('total_corresponsales', sa.Integer(), server_default='0'),
        sa.Column('total_conciliados', sa.Integer(), server_default='0'),
        sa.Column('total_multiples', sa.Integer(), server_default='0'),
        sa.Column('total_no_concilia', sa.Integer(), server_default='0'),
        sa.Column('valor_total', sa.Float(), server_default='0'),
        sa.Column('valor_conciliado', sa.Float(), server_default='0'),
        sa.Column('diferencia_internas_vs_corresp', sa.Float(), server_default='0'),
        sa.Column('excel_bytes', sa.LargeBinary(), nullable=True),
        sa.Column('excel_filename', sa.String(length=255), nullable=True),
        sa.Column('kpis_json', sa.Text(), nullable=True),
        sa.Column('notified_email', sa.Boolean(), server_default=sa.text('false')),
    )
    op.create_index('ix_payment_runs_started', 'payment_reconciliation_runs', ['started_at'])

    op.create_table(
        'payment_reconciliation_items',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('run_id', sa.Integer(), sa.ForeignKey('payment_reconciliation_runs.id', ondelete='CASCADE'), nullable=False),
        sa.Column('origen', sa.String(length=64), nullable=False),
        sa.Column('estado', sa.String(length=32), nullable=False),
        sa.Column('fila_origen', sa.Integer(), nullable=True),
        sa.Column('cus', sa.String(length=64), nullable=True),
        sa.Column('cedula', sa.String(length=64), nullable=True),
        sa.Column('valor', sa.Float(), server_default='0'),
        sa.Column('fecha', sa.String(length=32), nullable=True),
        sa.Column('contrato_recup', sa.String(length=64), nullable=True),
        sa.Column('metodo_match', sa.String(length=32), nullable=True),
        sa.Column('fuente_recaudo', sa.String(length=64), nullable=True),
        sa.Column('diagnostico', sa.Text(), nullable=True),
        sa.Column('accion', sa.Text(), nullable=True),
    )
    op.create_index('ix_payment_items_run', 'payment_reconciliation_items', ['run_id'])
    op.create_index('ix_payment_items_estado', 'payment_reconciliation_items', ['estado'])
    op.create_index('ix_payment_items_origen', 'payment_reconciliation_items', ['origen'])
    op.create_index('ix_payment_items_cedula', 'payment_reconciliation_items', ['cedula'])


def downgrade() -> None:
    op.drop_index('ix_payment_items_cedula', table_name='payment_reconciliation_items')
    op.drop_index('ix_payment_items_origen', table_name='payment_reconciliation_items')
    op.drop_index('ix_payment_items_estado', table_name='payment_reconciliation_items')
    op.drop_index('ix_payment_items_run', table_name='payment_reconciliation_items')
    op.drop_table('payment_reconciliation_items')
    op.drop_index('ix_payment_runs_started', table_name='payment_reconciliation_runs')
    op.drop_table('payment_reconciliation_runs')
