"""add payments cache columns + extend audit_logs with semantic events

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-05-22 13:30:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c3d4e5f6a7b8'
down_revision: Union[str, Sequence[str], None] = 'b2c3d4e5f6a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- payments cache ---
    op.add_column('payment_reconciliation_runs', sa.Column('input_hash', sa.String(length=64), nullable=True))
    op.add_column('payment_reconciliation_runs', sa.Column('served_from_cache_of', sa.Integer(), nullable=True))
    op.create_index('ix_payment_runs_input_hash', 'payment_reconciliation_runs', ['input_hash'])

    # --- audit semantico ---
    op.add_column('audit_logs', sa.Column('event_type', sa.String(length=64), nullable=True))
    op.add_column('audit_logs', sa.Column('severity', sa.String(length=16), nullable=False, server_default='INFO'))
    op.add_column('audit_logs', sa.Column('changes_json', sa.Text(), nullable=True))
    op.create_index('ix_audit_logs_event_type', 'audit_logs', ['event_type'])
    op.create_index('ix_audit_logs_severity', 'audit_logs', ['severity'])


def downgrade() -> None:
    op.drop_index('ix_audit_logs_severity', table_name='audit_logs')
    op.drop_index('ix_audit_logs_event_type', table_name='audit_logs')
    op.drop_column('audit_logs', 'changes_json')
    op.drop_column('audit_logs', 'severity')
    op.drop_column('audit_logs', 'event_type')

    op.drop_index('ix_payment_runs_input_hash', table_name='payment_reconciliation_runs')
    op.drop_column('payment_reconciliation_runs', 'served_from_cache_of')
    op.drop_column('payment_reconciliation_runs', 'input_hash')
