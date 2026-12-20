"""restrict invoice and payment dates

Revision ID: 011
Revises: 010
Create Date: 2026-12-19

"""

from alembic import op


revision = '011'
down_revision = '010'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        for table, name, expression in (
            ('invoices', 'ck_invoice_invoiced_date_not_future', 'invoiced_date <= CURRENT_DATE'),
            ('invoices', 'ck_invoice_date_range_valid', 'date_from <= date_to'),
            ('invoice_payments', 'ck_invoice_payment_payment_date_not_future', 'payment_date <= CURRENT_DATE'),
        ):
            op.execute(
                f'ALTER TABLE {table} ADD CONSTRAINT {name} '
                f'CHECK ({expression}) NOT VALID'
            )
    else:
        with op.batch_alter_table('invoices', schema=None) as batch_op:
            batch_op.create_check_constraint(
                'ck_invoice_invoiced_date_not_future',
                'invoiced_date <= CURRENT_DATE',
            )
            batch_op.create_check_constraint(
                'ck_invoice_date_range_valid',
                'date_from <= date_to',
            )

        with op.batch_alter_table('invoice_payments', schema=None) as batch_op:
            batch_op.create_check_constraint(
                'ck_invoice_payment_payment_date_not_future',
                'payment_date <= CURRENT_DATE',
            )


def downgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        for table, name in (
            ('invoice_payments', 'ck_invoice_payment_payment_date_not_future'),
            ('invoices', 'ck_invoice_date_range_valid'),
            ('invoices', 'ck_invoice_invoiced_date_not_future'),
        ):
            op.execute(f'ALTER TABLE {table} DROP CONSTRAINT {name}')
    else:
        with op.batch_alter_table('invoice_payments', schema=None) as batch_op:
            batch_op.drop_constraint(
                'ck_invoice_payment_payment_date_not_future',
                type_='check',
            )

        with op.batch_alter_table('invoices', schema=None) as batch_op:
            for name in (
                'ck_invoice_date_range_valid',
                'ck_invoice_date_to_not_future',
                'ck_invoice_date_from_not_future',
                'ck_invoice_invoiced_date_not_future',
            ):
                batch_op.drop_constraint(name, type_='check')
