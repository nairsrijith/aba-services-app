"""add employee color scheme preference

Revision ID: 017
Revises: 016
Create Date: 2026-12-26

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = '017'
down_revision = '016'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_columns = {
        column['name']
        for column in inspector.get_columns('employees')
    } if 'employees' in inspector.get_table_names() else set()

    if 'color_scheme_preference' not in existing_columns:
        op.add_column(
            'employees',
            sa.Column(
                'color_scheme_preference',
                sa.String(length=30),
                nullable=False,
                server_default='blue',
            ),
        )


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    if 'employees' in inspector.get_table_names():
        existing_columns = {
            column['name']
            for column in inspector.get_columns('employees')
        }
        if 'color_scheme_preference' in existing_columns:
            op.drop_column('employees', 'color_scheme_preference')
