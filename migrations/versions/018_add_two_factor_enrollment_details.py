"""add two-factor enrollment details

Revision ID: 018
Revises: 017
Create Date: 2026-12-26

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect


revision = '018'
down_revision = '017'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_columns = {
        column['name']
        for column in inspector.get_columns('employees')
    } if 'employees' in inspector.get_table_names() else set()

    if 'two_factor_authenticator_app' not in existing_columns:
        op.add_column(
            'employees',
            sa.Column('two_factor_authenticator_app', sa.String(length=80), nullable=True),
        )
    if 'two_factor_device_name' not in existing_columns:
        op.add_column(
            'employees',
            sa.Column('two_factor_device_name', sa.String(length=80), nullable=True),
        )


def downgrade():
    bind = op.get_bind()
    if 'employees' in inspect(bind).get_table_names():
        existing_columns = {
            column['name']
            for column in inspect(bind).get_columns('employees')
        }
        if 'two_factor_device_name' in existing_columns:
            op.drop_column('employees', 'two_factor_device_name')
        if 'two_factor_authenticator_app' in existing_columns:
            op.drop_column('employees', 'two_factor_authenticator_app')
