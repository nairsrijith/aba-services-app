"""Associate mileage entries with paystubs.

Revision ID: 010
Revises: 009
Create Date: 2026-12-02
"""
from alembic import op
import sqlalchemy as sa


revision = '010'
down_revision = '009'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('mileages') as batch_op:
        batch_op.add_column(sa.Column('paystub_id', sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            'fk_mileages_paystub_id_paystubs',
            'paystubs',
            ['paystub_id'],
            ['id']
        )
        batch_op.create_index('ix_mileages_paystub_id', ['paystub_id'])

    bind = op.get_bind()
    mileages = sa.table(
        'mileages',
        sa.column('id', sa.Integer()),
        sa.column('employee_id', sa.Integer()),
        sa.column('date', sa.Date()),
        sa.column('is_paid', sa.Boolean()),
        sa.column('paystub_id', sa.Integer())
    )
    paystubs = sa.table(
        'paystubs',
        sa.column('id', sa.Integer()),
        sa.column('employee_id', sa.Integer()),
        sa.column('period_start', sa.Date()),
        sa.column('period_end', sa.Date())
    )
    legacy_matches = bind.execute(
        sa.select(mileages.c.id, paystubs.c.id)
        .select_from(mileages.join(
            paystubs,
            sa.and_(
                mileages.c.employee_id == paystubs.c.employee_id,
                mileages.c.date >= paystubs.c.period_start,
                mileages.c.date <= paystubs.c.period_end
            )
        ))
        .where(mileages.c.is_paid.is_(True))
    ).all()

    matches = {}
    for mileage_id, paystub_id in legacy_matches:
        matches[mileage_id] = paystub_id if mileage_id not in matches else None

    for mileage_id, paystub_id in matches.items():
        if paystub_id is not None:
            bind.execute(
                mileages.update()
                .where(mileages.c.id == mileage_id)
                .values(paystub_id=paystub_id)
            )


def downgrade():
    with op.batch_alter_table('mileages') as batch_op:
        batch_op.drop_index('ix_mileages_paystub_id')
        batch_op.drop_constraint('fk_mileages_paystub_id_paystubs', type_='foreignkey')
        batch_op.drop_column('paystub_id')
