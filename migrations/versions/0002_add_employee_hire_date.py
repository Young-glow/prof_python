"""add employee hire_date

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-07 19:25:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # plain ALTER TABLE ... ADD COLUMN: keeps all CHECK / FOREIGN KEY constraints
    op.add_column("employees", sa.Column("hire_date", sa.Date(), nullable=True))


def downgrade() -> None:
    # ALTER TABLE ... DROP COLUMN (SQLite >= 3.35)
    op.drop_column("employees", "hire_date")
