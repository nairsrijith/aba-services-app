"""add actor details to invoice status history

Revision ID: 015
Revises: 014
Create Date: 2026-12-20

"""

from alembic import op
import sqlalchemy as sa


revision = '015'
down_revision = '014'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('invoice_status_history', schema=None) as batch_op:
        batch_op.add_column(sa.Column('action_by_id', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('action_by_name', sa.String(length=101), nullable=True))
        batch_op.add_column(sa.Column('action_by_email', sa.String(length=120), nullable=True))

    bind = op.get_bind()
    super_user = bind.execute(
        sa.text(
            "SELECT id, firstname, lastname, email FROM employees "
            "WHERE user_type = 'super' ORDER BY id LIMIT 1"
        )
    ).first()

    if super_user:
        bind.execute(
            sa.text(
                "UPDATE invoice_status_history SET "
                "action_by_id = :id, "
                "action_by_name = :name, "
                "action_by_email = :email "
                "WHERE action_by_id IS NULL"
            ),
            {
                'id': super_user.id,
                'name': f"{super_user.firstname or ''} {super_user.lastname or ''}".strip(),
                'email': super_user.email,
            },
        )


def downgrade():
    with op.batch_alter_table('invoice_status_history', schema=None) as batch_op:
        batch_op.drop_column('action_by_email')
        batch_op.drop_column('action_by_name')
        batch_op.drop_column('action_by_id')
