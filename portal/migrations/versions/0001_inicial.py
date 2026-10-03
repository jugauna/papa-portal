"""Usuarios, sesiones, instalaciones, versiones y errores.

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

FECHA = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "usuarios",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(40), nullable=False),
        sa.Column("nombre", sa.String(120), nullable=False, server_default=""),
        sa.Column("password_hash", sa.String(100), nullable=False),
        sa.Column("rol", sa.String(20), nullable=False, server_default="usuario"),
        sa.Column("activo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("creado", FECHA, nullable=False),
        sa.Column("ultimo_ingreso", FECHA, nullable=True),
    )
    op.create_index("ix_usuarios_username", "usuarios", ["username"], unique=True)

    op.create_table(
        "sesiones",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False),
        sa.Column("creada", FECHA, nullable=False),
        sa.Column("vence", FECHA, nullable=False),
    )
    op.create_index("ix_sesiones_usuario_id", "sesiones", ["usuario_id"])

    op.create_table(
        "instalaciones",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("usuario_id", sa.Integer(), sa.ForeignKey("usuarios.id"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("equipo", sa.String(120), nullable=False, server_default=""),
        sa.Column("plataforma", sa.String(20), nullable=False, server_default="windows"),
        sa.Column("sistema", sa.String(120), nullable=False, server_default=""),
        sa.Column("version", sa.String(40), nullable=False, server_default=""),
        sa.Column("commit_web", sa.String(40), nullable=False, server_default=""),
        sa.Column("primera_vez", FECHA, nullable=False),
        sa.Column("ultima_vez", FECHA, nullable=False),
        sa.Column("revocada", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_index("ix_instalaciones_usuario_id", "instalaciones", ["usuario_id"])
    op.create_index("ix_instalaciones_token_hash", "instalaciones", ["token_hash"], unique=True)

    op.create_table(
        "versiones",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("version", sa.String(40), nullable=False),
        sa.Column("plataforma", sa.String(20), nullable=False),
        sa.Column("archivo", sa.String(200), nullable=False),
        sa.Column("tamano", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("notas", sa.Text(), nullable=False, server_default=""),
        sa.Column("publicada", FECHA, nullable=False),
        sa.Column("activa", sa.Boolean(), nullable=False, server_default=sa.true()),
    )

    op.create_table(
        "errores_grupos",
        sa.Column("huella", sa.String(40), primary_key=True),
        sa.Column("tipo", sa.String(120), nullable=False),
        sa.Column("titulo", sa.String(300), nullable=False),
        sa.Column("estado", sa.String(20), nullable=False, server_default="abierto"),
        sa.Column("corregido_en", sa.String(40), nullable=False, server_default=""),
        sa.Column("cantidad", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("primera_vez", FECHA, nullable=False),
        sa.Column("ultima_vez", FECHA, nullable=False),
        sa.Column("ultima_version", sa.String(40), nullable=False, server_default=""),
    )

    op.create_table(
        "errores_eventos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("huella", sa.String(40), sa.ForeignKey("errores_grupos.huella", ondelete="CASCADE"), nullable=False),
        sa.Column("instalacion_id", sa.String(36), sa.ForeignKey("instalaciones.id"), nullable=False),
        sa.Column("version", sa.String(40), nullable=False, server_default=""),
        sa.Column("mensaje", sa.Text(), nullable=False, server_default=""),
        sa.Column("traza", sa.Text(), nullable=False, server_default=""),
        sa.Column("contexto", sa.Text(), nullable=False, server_default=""),
        sa.Column("ocurrido", FECHA, nullable=False),
        sa.Column("recibido", FECHA, nullable=False),
    )
    op.create_index("ix_errores_eventos_huella", "errores_eventos", ["huella"])
    op.create_index("ix_errores_eventos_instalacion_id", "errores_eventos", ["instalacion_id"])


def downgrade() -> None:
    for tabla in ("errores_eventos", "errores_grupos", "versiones", "instalaciones", "sesiones", "usuarios"):
        op.drop_table(tabla)
