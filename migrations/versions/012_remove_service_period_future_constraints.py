"""remove overly broad future constraints from invoice service periods

Revision ID: 012
Revises: 011
Create Date: 2026-12-19

"""

from alembic import op


revision = '012'
down_revision = '011'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        for name in (
            'ck_invoice_date_from_not_future',
            'ck_invoice_date_to_not_future',
        ):
            op.execute(f'ALTER TABLE invoices DROP CONSTRAINT IF EXISTS {name}')


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute(
            'ALTER TABLE invoices ADD CONSTRAINT ck_invoice_date_from_not_future '
            'CHECK (date_from <= CURRENT_DATE) NOT VALID'
        )
        op.execute(
            'ALTER TABLE invoices ADD CONSTRAINT ck_invoice_date_to_not_future '
            'CHECK (date_to <= CURRENT_DATE) NOT VALID'
        )
