"""add excluded_from_monitoring

Revision ID: 005
Revises: 004
Create Date: 2026-01-23 17:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '005'
down_revision: Union[str, None] = '004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Добавляем колонку excluded_from_monitoring с значением по умолчанию False
    op.add_column('projects', sa.Column('excluded_from_monitoring', sa.Boolean(), nullable=False, server_default='0'))


def downgrade() -> None:
    # Удаляем колонку при откате
    op.drop_column('projects', 'excluded_from_monitoring')
