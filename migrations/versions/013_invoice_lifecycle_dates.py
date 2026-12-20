"""add invoice send history and nullable lifecycle dates

Revision ID: 013
Revises: 012
Create Date: 2026-12-19

"""

from alembic import op
import sqlalchemy as sa


revision = '013'
down_revision = '012'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('invoices', schema=None) as batch_op:
        batch_op.alter_column('invoiced_date', existing_type=sa.Date(), nullable=True)
        batch_op.alter_column('payby_date', existing_type=sa.Date(), nullable=True)
        batch_op.add_column(sa.Column('last_sent_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('sent_count', sa.Integer(), nullable=False, server_default='0'))

    op.execute("""
        UPDATE invoices
        SET invoiced_date = NULL, payby_date = NULL
        WHERE status = 'Draft'
    """)
    op.execute("""
        UPDATE invoices
        SET sent_count = CASE WHEN sent_count IS NULL THEN 0 ELSE sent_count END
        WHERE status IS NOT NULL
    """)

    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute(
            'ALTER TABLE invoices DROP CONSTRAINT IF EXISTS '
            'ck_invoice_invoiced_date_not_future'
        )
        op.execute(
            'ALTER TABLE invoices ADD CONSTRAINT '
            'ck_invoice_invoiced_date_not_future '
            'CHECK (invoiced_date IS NULL OR invoiced_date <= CURRENT_DATE)'
        )


def downgrade():
    op.execute("""
        UPDATE invoices
        SET invoiced_date = COALESCE(invoiced_date, date_from),
            payby_date = COALESCE(payby_date, invoiced_date)
        WHERE invoiced_date IS NULL
    """)
    op.execute("""
        UPDATE invoices
        SET payby_date = COALESCE(payby_date, CURRENT_DATE)
    """)

    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute(
            'ALTER TABLE invoices DROP CONSTRAINT IF EXISTS '
            'ck_invoice_invoiced_date_not_future'
        )
        op.execute(
            'ALTER TABLE invoices ADD CONSTRAINT '
            'ck_invoice_invoiced_date_not_future '
            'CHECK (invoiced_date <= CURRENT_DATE)'
        )

    with op.batch_alter_table('invoices', schema=None) as batch_op:
        batch_op.drop_column('sent_count')
        batch_op.drop_column('last_sent_at')
        batch_op.alter_column('payby_date', existing_type=sa.Date(), nullable=False)
        batch_op.alter_column('invoiced_date', existing_type=sa.Date(), nullable=False)
