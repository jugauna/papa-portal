"""Usuarios, sesiones del navegador y tokens de las instalaciones."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

import bcrypt
from sqlalchemy.orm import Session

from portal.config import settings
from portal.models import Instalacion, Sesion, Usuario, ahora

ROLES = ("admin", "usuario")
USERNAME_RE = re.compile(r"^[a-z0-9._-]{3,40}$")
COOKIE = "portal_sesion"


class ErrorUsuario(Exception):
    """Error para mostrarle a la persona tal cual."""


def normalizar(username: str) -> str:
    return (username or "").strip().lower()


def validar_username(username: str) -> str:
    valor = normalizar(username)
    if not USERNAME_RE.match(valor):
        raise ErrorUsuario("Usuario: 3–40 caracteres (letras, números, . _ -)")
    return valor


def validar_password(password: str) -> str:
    if len(password or "") < 8:
        raise ErrorUsuario("La contraseña debe tener al menos 8 caracteres")
    return password


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verificar_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


def sha256(texto: str) -> str:
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def como_utc(valor: datetime | None) -> datetime | None:
    if valor is not None and valor.tzinfo is None:
        return valor.replace(tzinfo=timezone.utc)
    return valor


# --- usuarios -----------------------------------------------------------------------------


def crear_usuario(db: Session, username: str, password: str, rol: str = "usuario", nombre: str = "") -> Usuario:
    if rol not in ROLES:
        raise ErrorUsuario("Rol inválido")
    username = validar_username(username)
    if db.query(Usuario).filter(Usuario.username == username).one_or_none():
        raise ErrorUsuario("Ya existe un usuario con ese nombre")
    usuario = Usuario(
        username=username,
        nombre=(nombre or "").strip()[:120],
        password_hash=hash_password(validar_password(password)),
        rol=rol,
        activo=True,
    )
    db.add(usuario)
    db.commit()
    return usuario


def admins_activos(db: Session) -> int:
    return db.query(Usuario).filter(Usuario.rol == "admin", Usuario.activo.is_(True)).count()


def bootstrap_admin(db: Session) -> Usuario | None:
    if db.query(Usuario).count():
        return None
    password = (settings.bootstrap_admin_password or "").strip()
    if not password:
        return None
    usuario = crear_usuario(db, settings.bootstrap_admin_user or "admin", password, rol="admin", nombre="Administrador")
    usuario.licencia = True
    db.commit()
    return usuario


# Intentos fallidos por usuario e IP: 5 en 15 minutos bloquean ese par por 15 minutos.
_FALLOS: dict[tuple[str, str], list[float]] = {}
VENTANA_S = 15 * 60
MAX_FALLOS = 5


def _bloqueado(clave: tuple[str, str]) -> bool:
    limite = time.monotonic() - VENTANA_S
    intentos = [t for t in _FALLOS.get(clave, []) if t > limite]
    _FALLOS[clave] = intentos
    return len(intentos) >= MAX_FALLOS


def autenticar(db: Session, username: str, password: str, ip: str) -> Usuario:
    clave = (normalizar(username), ip or "")
    if _bloqueado(clave):
        raise ErrorUsuario("Demasiados intentos. Probá de nuevo en 15 minutos.")
    usuario = db.query(Usuario).filter(Usuario.username == normalizar(username)).one_or_none()
    if not usuario or not verificar_password(password or "", usuario.password_hash) or not usuario.activo:
        _FALLOS.setdefault(clave, []).append(time.monotonic())
        raise ErrorUsuario("Usuario o contraseña incorrectos")
    _FALLOS.pop(clave, None)
    usuario.ultimo_ingreso = ahora()
    db.commit()
    return usuario


# --- sesiones del navegador ----------------------------------------------------------------


def crear_sesion(db: Session, usuario: Usuario) -> str:
    token = secrets.token_urlsafe(32)
    momento = ahora()
    db.query(Sesion).filter(Sesion.vence < momento).delete()
    db.add(Sesion(id=sha256(token), usuario_id=usuario.id, creada=momento, vence=momento + timedelta(days=settings.session_days)))
    db.commit()
    return token


def usuario_de_sesion(db: Session, token: str | None) -> Usuario | None:
    if not token:
        return None
    sesion = db.get(Sesion, sha256(token))
    if not sesion or como_utc(sesion.vence) < ahora() or not sesion.usuario.activo:
        return None
    return sesion.usuario


def cerrar_sesion(db: Session, token: str | None) -> None:
    if token:
        db.query(Sesion).filter(Sesion.id == sha256(token)).delete()
        db.commit()


def cerrar_sesiones_de(db: Session, usuario: Usuario) -> None:
    db.query(Sesion).filter(Sesion.usuario_id == usuario.id).delete()
    db.commit()


def csrf(token: str) -> str:
    """Token de formulario atado a la sesión: un sitio ajeno no lo puede adivinar."""
    return hmac.new(settings.auth_secret.encode("utf-8"), token.encode("utf-8"), hashlib.sha256).hexdigest()[:32]


def csrf_valido(token: str | None, enviado: str | None) -> bool:
    return bool(token) and hmac.compare_digest(csrf(token), enviado or "")


# --- instalaciones -------------------------------------------------------------------------


def vincular(db: Session, usuario: Usuario, instalacion_id: str, datos: dict) -> str:
    """Asocia una instalación al usuario y le da un token nuevo (el anterior deja de valer)."""
    token = secrets.token_urlsafe(32)
    fila = db.get(Instalacion, instalacion_id)
    if fila is None:
        fila = Instalacion(id=instalacion_id, usuario_id=usuario.id, token_hash=sha256(token))
        db.add(fila)
    fila.usuario_id = usuario.id
    fila.token_hash = sha256(token)
    fila.revocada = False
    actualizar_instalacion(fila, datos)
    db.commit()
    return token


def actualizar_instalacion(fila: Instalacion, datos: dict) -> None:
    for campo, largo in (("equipo", 120), ("plataforma", 20), ("sistema", 120), ("version", 40), ("commit_web", 40)):
        valor = datos.get(campo)
        if valor:
            setattr(fila, campo, str(valor)[:largo])
    fila.ultima_vez = ahora()


def instalacion_de_token(db: Session, token: str | None) -> Instalacion | None:
    if not token:
        return None
    fila = db.query(Instalacion).filter(Instalacion.token_hash == sha256(token)).one_or_none()
    if not fila or fila.revocada or not fila.usuario.activo:
        return None
    return fila
