"""add warnings_json to payment_reconciliation_runs

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-05-22 20:50:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd4e5f6a7b8c9'
down_revision: Union[str, Sequence[str], None] = 'c3d4e5f6a7b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('payment_reconciliation_runs', sa.Column('warnings_json', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('payment_reconciliation_runs', 'warnings_json')
