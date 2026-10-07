"""Licencia de Papa Field por usuario. Los administradores que ya existían quedan con licencia
sin vencimiento.

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("usuarios") as tabla:
        tabla.add_column(sa.Column("licencia", sa.Boolean(), nullable=False, server_default=sa.false()))
        tabla.add_column(sa.Column("licencia_hasta", sa.Date(), nullable=True))
    op.execute("UPDATE usuarios SET licencia = 1 WHERE rol = 'admin'")


def downgrade() -> None:
    with op.batch_alter_table("usuarios") as tabla:
        tabla.drop_column("licencia_hasta")
        tabla.drop_column("licencia")
