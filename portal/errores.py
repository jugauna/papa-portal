"""Errores que mandan las desktops. Solo la falla: nada de proyectos ni datos de campo."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime

from sqlalchemy.orm import Session

from portal import avisos
from portal.auth import como_utc
from portal.models import EventoError, GrupoError, Instalacion, ahora
from portal.versiones import mas_nueva

MAX_POR_ENVIO = 50
LARGO = {"tipo": 120, "mensaje": 2000, "traza": 20000, "contexto": 2000, "version": 40}
# Líneas 'File "...", line N, in funcion' de una traza de Python.
MARCO_RE = re.compile(r'File "(?P<archivo>[^"]+)", line \d+, in (?P<funcion>\S+)')


def huella(tipo: str, traza: str) -> str:
    """Tipo + archivo y función de los últimos marcos, sin números de línea ni rutas de cada equipo:
    el mismo bug cae en el mismo grupo aunque cambie la versión o la carpeta de instalación."""
    marcos = [
        f"{m.group('archivo').replace(chr(92), '/').rsplit('/', 1)[-1]}:{m.group('funcion')}"
        for m in MARCO_RE.finditer(traza or "")
    ]
    base = "|".join([tipo or ""] + marcos[-4:])
    return hashlib.sha1(base.encode("utf-8")).hexdigest()


def _texto(valor, campo: str) -> str:
    return str(valor or "")[: LARGO[campo]]


def _fecha(valor) -> datetime:
    try:
        return como_utc(datetime.fromisoformat(str(valor))) or ahora()
    except ValueError:
        return ahora()


def registrar(db: Session, instalacion: Instalacion, errores: list[dict]) -> int:
    guardados = 0
    nuevos: list[str] = []
    equipo = instalacion.equipo or instalacion.id[:8]
    for error in errores[:MAX_POR_ENVIO]:
        tipo = _texto(error.get("tipo"), "tipo") or "Error"
        mensaje = _texto(error.get("mensaje"), "mensaje")
        traza = _texto(error.get("traza"), "traza")
        version = _texto(error.get("version") or instalacion.version, "version")
        ocurrido = _fecha(error.get("ocurrido"))
        clave = huella(tipo, traza)
        grupo = db.get(GrupoError, clave)
        if grupo is None:
            titulo = (mensaje.splitlines() or [""])[0][:250]
            grupo = GrupoError(
                huella=clave,
                tipo=tipo,
                titulo=f"{tipo}: {titulo}" if titulo else tipo,
                cantidad=0,
                primera_vez=ocurrido,
                ultima_vez=ocurrido,
            )
            db.add(grupo)
            nuevos.append(f"Error nuevo en {version or '?'} ({equipo}): {grupo.titulo[:200]}")
        elif grupo.estado == "corregido" and (not grupo.corregido_en or not mas_nueva(grupo.corregido_en, version)):
            # Volvió a pasar en la versión que lo corregía o en una posterior: se reabre.
            grupo.estado = "abierto"
            nuevos.append(f"Error reabierto en {version or '?'} ({equipo}): {grupo.titulo[:200]}")
        grupo.cantidad += 1
        if ocurrido >= como_utc(grupo.ultima_vez):
            grupo.ultima_vez = ocurrido
            grupo.ultima_version = version
        db.add(
            EventoError(
                huella=clave,
                instalacion_id=instalacion.id,
                version=version,
                mensaje=mensaje,
                traza=traza,
                contexto=_texto(error.get("contexto"), "contexto"),
                ocurrido=ocurrido,
            )
        )
        db.flush()
        guardados += 1
    db.commit()
    avisos.notificar(nuevos)
    return guardados
