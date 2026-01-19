"""Add CLOSED state to projectstate enum

Revision ID: 003_add_closed_state
Revises: 002_add_is_admin
Create Date: 2026-01-18 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "003_add_closed_state"
down_revision: Union[str, None] = "002_add_is_admin"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_STATES = ["NOT_AGREED", "IN_APPROVAL", "AGREED", "CLOSED"]


def upgrade() -> None:
    conn = op.get_bind()
    if conn.dialect.name == "postgresql":
        op.execute("ALTER TYPE projectstate ADD VALUE IF NOT EXISTS 'CLOSED'")
    else:
        # Для SQLite/других диалектов пересоздаем constraint через batch_alter_table
        project_state = sa.Enum(*NEW_STATES, name="projectstate")
        with op.batch_alter_table("projects") as batch_op:
            batch_op.alter_column("state", type_=project_state)


def downgrade() -> None:
    # Удалять значение из enum в Postgres сложно без пересоздания,
    # поэтому оставляем CLOSED и просто приводим тип к новым значениям.
    conn = op.get_bind()
    if conn.dialect.name == "postgresql":
        # Ничего не делаем — откат не поддерживается без пересоздания enum
        pass
    else:
        project_state = sa.Enum("NOT_AGREED", "IN_APPROVAL", "AGREED", name="projectstate")
        with op.batch_alter_table("projects") as batch_op:
            batch_op.alter_column("state", type_=project_state)
