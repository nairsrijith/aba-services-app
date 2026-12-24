"""add invoice status history

Revision ID: 014
Revises: 013
Create Date: 2026-12-20

"""

from alembic import op
import sqlalchemy as sa


revision = '014'
down_revision = '013'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'invoice_status_history',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('invoice_id', sa.Integer(), nullable=True),
        sa.Column('invoice_number', sa.String(length=25), nullable=False),
        sa.Column('from_status', sa.String(length=25), nullable=True),
        sa.Column('to_status', sa.String(length=25), nullable=False),
        sa.Column('details', sa.Text(), nullable=True),
        sa.Column('changed_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_invoice_status_history_invoice_id',
        'invoice_status_history',
        ['invoice_id'],
        unique=False,
    )
    op.create_index(
        'ix_invoice_status_history_invoice_number',
        'invoice_status_history',
        ['invoice_number'],
        unique=False,
    )


def downgrade():
    op.drop_index(
        'ix_invoice_status_history_invoice_number',
        table_name='invoice_status_history',
    )
    op.drop_index(
        'ix_invoice_status_history_invoice_id',
        table_name='invoice_status_history',
    )
    op.drop_table('invoice_status_history')
