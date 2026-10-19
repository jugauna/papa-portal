"""Informes de cosido de las desktops (cómo terminó cada cosido, con sus alertas).

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

FECHA = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "cosidos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("instalacion_id", sa.String(36), sa.ForeignKey("instalaciones.id"), nullable=False),
        sa.Column("version", sa.String(40), nullable=False, server_default=""),
        sa.Column("ocurrido", FECHA, nullable=False),
        sa.Column("recibido", FECHA, nullable=False),
        sa.Column("sensor", sa.String(20), nullable=False, server_default=""),
        sa.Column("preset", sa.String(20), nullable=False, server_default=""),
        sa.Column("resultado", sa.String(10), nullable=False, server_default="ok"),
        sa.Column("fotos", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ubicadas", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("puntos", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("resolucion_cm", sa.Float(), nullable=False, server_default="0"),
        sa.Column("segundos", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("etapas", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("alertas", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("mensaje", sa.Text(), nullable=False, server_default=""),
        sa.Column("cola", sa.Text(), nullable=False, server_default=""),
    )
    op.create_index("ix_cosidos_instalacion_id", "cosidos", ["instalacion_id"])
    op.create_index("ix_cosidos_ocurrido", "cosidos", ["ocurrido"])


def downgrade() -> None:
    op.drop_table("cosidos")
