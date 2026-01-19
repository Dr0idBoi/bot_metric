"""add clients field and remove IN_APPROVAL state

Revision ID: 004
Revises: 003
Create Date: 2026-01-19 22:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '004'
down_revision: Union[str, None] = '003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Добавляем поле clients и обновляем enum ProjectState."""
    # Добавляем поле clients
    op.add_column('projects', sa.Column('clients', sa.Text(), nullable=True))
    
    # Обновляем все проекты со статусом IN_APPROVAL на NOT_AGREED
    op.execute("UPDATE projects SET state = 'NOT_AGREED' WHERE state = 'IN_APPROVAL'")


def downgrade() -> None:
    """Откатываем изменения."""
    # Удаляем поле clients
    op.drop_column('projects', 'clients')
