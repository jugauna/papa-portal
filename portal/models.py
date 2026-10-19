from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from portal.db import Base


def ahora() -> datetime:
    return datetime.now(timezone.utc)


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    nombre: Mapped[str] = mapped_column(String(120), default="")
    password_hash: Mapped[str] = mapped_column(String(100))
    rol: Mapped[str] = mapped_column(String(20), default="usuario")  # admin | usuario
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    creado: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora)
    ultimo_ingreso: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Sin licencia, Papa Field tiene 30 días de prueba y después queda en solo lectura.
    licencia: Mapped[bool] = mapped_column(Boolean, default=False)
    licencia_hasta: Mapped[date | None] = mapped_column(Date, nullable=True)  # None: sin vencimiento

    instalaciones: Mapped[list["Instalacion"]] = relationship(back_populates="usuario")


class Sesion(Base):
    """Sesión del navegador. El id es el sha256 del token de la cookie."""

    __tablename__ = "sesiones"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    creada: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora)
    vence: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    usuario: Mapped[Usuario] = relationship()


class Instalacion(Base):
    """Una Papa Field instalada. El id lo genera la desktop la primera vez que abre."""

    __tablename__ = "instalaciones"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    equipo: Mapped[str] = mapped_column(String(120), default="")
    plataforma: Mapped[str] = mapped_column(String(20), default="windows")  # windows | macos
    sistema: Mapped[str] = mapped_column(String(120), default="")
    version: Mapped[str] = mapped_column(String(40), default="")
    commit_web: Mapped[str] = mapped_column(String(40), default="")
    primera_vez: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora)
    ultima_vez: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora)
    revocada: Mapped[bool] = mapped_column(Boolean, default=False)

    usuario: Mapped[Usuario] = relationship(back_populates="instalaciones")


class Version(Base):
    __tablename__ = "versiones"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[str] = mapped_column(String(40))
    plataforma: Mapped[str] = mapped_column(String(20))
    archivo: Mapped[str] = mapped_column(String(200))  # nombre dentro de releases_dir
    tamano: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    notas: Mapped[str] = mapped_column(Text, default="")
    publicada: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora)
    activa: Mapped[bool] = mapped_column(Boolean, default=True)


class GrupoError(Base):
    """Errores con la misma huella (tipo + funciones de la traza) se agrupan."""

    __tablename__ = "errores_grupos"

    huella: Mapped[str] = mapped_column(String(40), primary_key=True)
    tipo: Mapped[str] = mapped_column(String(120))
    titulo: Mapped[str] = mapped_column(String(300))
    estado: Mapped[str] = mapped_column(String(20), default="abierto")  # abierto | corregido
    corregido_en: Mapped[str] = mapped_column(String(40), default="")
    cantidad: Mapped[int] = mapped_column(Integer, default=0)
    primera_vez: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora)
    ultima_vez: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora)
    ultima_version: Mapped[str] = mapped_column(String(40), default="")

    eventos: Mapped[list["EventoError"]] = relationship(back_populates="grupo", order_by="EventoError.id.desc()")


class EventoError(Base):
    __tablename__ = "errores_eventos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    huella: Mapped[str] = mapped_column(ForeignKey("errores_grupos.huella", ondelete="CASCADE"), index=True)
    instalacion_id: Mapped[str] = mapped_column(ForeignKey("instalaciones.id"), index=True)
    version: Mapped[str] = mapped_column(String(40), default="")
    mensaje: Mapped[str] = mapped_column(Text, default="")
    traza: Mapped[str] = mapped_column(Text, default="")
    contexto: Mapped[str] = mapped_column(Text, default="")
    ocurrido: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    recibido: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora)

    grupo: Mapped[GrupoError] = relationship(back_populates="eventos")
    instalacion: Mapped[Instalacion] = relationship()


class Cosido(Base):
    """Cómo terminó un cosido de una desktop: resumen de etapas, alertas y, si falló, el final del registro."""

    __tablename__ = "cosidos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instalacion_id: Mapped[str] = mapped_column(ForeignKey("instalaciones.id"), index=True)
    version: Mapped[str] = mapped_column(String(40), default="")
    ocurrido: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    recibido: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=ahora)
    sensor: Mapped[str] = mapped_column(String(20), default="")  # rgb | ms
    preset: Mapped[str] = mapped_column(String(20), default="")
    resultado: Mapped[str] = mapped_column(String(10), default="ok")  # ok | fallo
    fotos: Mapped[int] = mapped_column(Integer, default=0)
    ubicadas: Mapped[int] = mapped_column(Integer, default=0)
    puntos: Mapped[int] = mapped_column(Integer, default=0)
    resolucion_cm: Mapped[float] = mapped_column(Float, default=0.0)
    segundos: Mapped[int] = mapped_column(Integer, default=0)
    etapas: Mapped[str] = mapped_column(Text, default="[]")  # JSON [[texto, segundos], ...]
    alertas: Mapped[str] = mapped_column(Text, default="[]")  # JSON [texto, ...]
    mensaje: Mapped[str] = mapped_column(Text, default="")
    cola: Mapped[str] = mapped_column(Text, default="")

    instalacion: Mapped[Instalacion] = relationship()
