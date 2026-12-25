"""add employee theme preference

Revision ID: 016
Revises: 015
Create Date: 2026-12-25

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = '016'
down_revision = '015'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_cols = {
        column['name']
        for column in inspector.get_columns('employees')
    } if 'employees' in inspector.get_table_names() else set()

    if 'theme_preference' not in existing_cols:
        op.add_column(
            'employees',
            sa.Column(
                'theme_preference',
                sa.String(length=10),
                nullable=False,
                server_default='system',
            ),
        )


def downgrade():
    bind = op.get_bind()
    if 'employees' in inspect(bind).get_table_names():
        existing_cols = {
            column['name']
            for column in inspect(bind).get_columns('employees')
        }
        if 'theme_preference' in existing_cols:
            op.drop_column('employees', 'theme_preference')
