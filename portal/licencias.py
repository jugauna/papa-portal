"""Licencias de Papa Field: el portal las firma (Ed25519) y la desktop las verifica sin internet.

Sin licencia, la desktop tiene 30 días de prueba desde la instalación y después queda en solo
lectura (papa_field/licencia.py). La licencia es del usuario: la reciben todas sus
instalaciones al ingresar y cada vez que buscan actualización.

El formato es base64url(json) + "." + base64url(firma), con el json
{"instalacion", "usuario", "hasta" (AAAA-MM-DD o null: sin vencimiento), "emitida"}.
La clave privada va en LICENCIA_CLAVE_PRIVADA (hex, 32 bytes); la pública está en la desktop.
"""

from __future__ import annotations

import base64
import json
from datetime import date

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from portal.config import settings
from portal.models import Instalacion, Usuario, ahora


def configurada() -> bool:
    return bool(settings.licencia_clave_privada)


def vigente(usuario: Usuario, hoy: date | None = None) -> bool:
    hoy = hoy or ahora().date()
    return bool(usuario.licencia) and (usuario.licencia_hasta is None or usuario.licencia_hasta >= hoy)


def _b64(dato: bytes) -> str:
    return base64.urlsafe_b64encode(dato).decode().rstrip("=")


def firmar(instalacion: Instalacion) -> str | None:
    """La licencia para esta instalación, o None si el usuario no tiene (la desktop borra la que
    tenía y vuelve a la prueba)."""
    usuario = instalacion.usuario
    if not usuario.licencia:
        return None
    contenido = {
        "instalacion": instalacion.id,
        "usuario": usuario.username,
        "hasta": usuario.licencia_hasta.isoformat() if usuario.licencia_hasta else None,
        "emitida": ahora().date().isoformat(),
    }
    mensaje = json.dumps(contenido, separators=(",", ":")).encode()
    clave = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(settings.licencia_clave_privada))
    return f"{_b64(mensaje)}.{_b64(clave.sign(mensaje))}"


def para_desktop(instalacion: Instalacion) -> dict:
    """El campo "licencia" de /api/v1/vincular y /api/v1/estado. Sin clave configurada no se
    manda: la desktop deja la licencia que tenga en vez de borrarla."""
    return {"licencia": firmar(instalacion)} if configurada() else {}


def texto(usuario: Usuario) -> tuple[str, str]:
    """Para las páginas: (texto, color de la marca)."""
    if not usuario.licencia:
        return "Prueba", "gris"
    if usuario.licencia_hasta is None:
        return "Sin vencimiento", "verde"
    fecha = usuario.licencia_hasta.strftime("%d/%m/%Y")
    return (f"Hasta {fecha}", "verde") if vigente(usuario) else (f"Venció {fecha}", "rojo")
