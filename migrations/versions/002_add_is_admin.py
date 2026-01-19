"""Add is_admin flag to employees

Revision ID: 002_add_is_admin
Revises: 001_initial
Create Date: 2026-01-16 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "002_add_is_admin"
down_revision: Union[str, None] = "001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "employees",
        sa.Column("is_admin", sa.Boolean(), nullable=False, server_default="false"),
    )
    # Drop server_default to align with model (default handled in ORM)
    op.alter_column("employees", "is_admin", server_default=None)


def downgrade() -> None:
    op.drop_column("employees", "is_admin")
