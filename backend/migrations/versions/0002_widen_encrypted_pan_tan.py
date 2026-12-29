"""Widen clients.pan and clients.tan to VARCHAR(255) for Fernet encryption at rest.

Revision ID: 0002_widen_encrypted_pan_tan
Revises: 0001
Create Date: 2026-12-28
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_widen_encrypted_pan_tan"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        return  # SQLite does not enforce VARCHAR length, and batch drop fails with FK PRAGMA ON.
    with op.batch_alter_table("clients") as batch_op:
        batch_op.alter_column("pan", existing_type=sa.String(length=10), type_=sa.String(length=255), existing_nullable=True)
        batch_op.alter_column("tan", existing_type=sa.String(length=10), type_=sa.String(length=255), existing_nullable=True)


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        return
    with op.batch_alter_table("clients") as batch_op:
        batch_op.alter_column("pan", existing_type=sa.String(length=255), type_=sa.String(length=10), existing_nullable=True)
        batch_op.alter_column("tan", existing_type=sa.String(length=255), type_=sa.String(length=10), existing_nullable=True)
