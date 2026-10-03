"""Instaladores publicados. Los archivos viven en releases_dir; la tabla dice cuáles se ofrecen."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from sqlalchemy.orm import Session

from portal.auth import ErrorUsuario
from portal.config import settings
from portal.models import Version

PLATAFORMAS = {"windows": "Windows", "macos": "Mac"}
VERSION_RE = re.compile(r"^\d+(\.\d+){1,3}$")


def clave(version: str) -> tuple[int, ...]:
    """'0.10.0' > '0.9.3'. Versiones mal escritas quedan al fondo."""
    if not VERSION_RE.match(version or ""):
        return (-1,)
    return tuple(int(parte) for parte in version.split("."))


def mas_nueva(a: str, b: str) -> bool:
    return clave(a) > clave(b)


def ultima(db: Session, plataforma: str) -> Version | None:
    filas = db.query(Version).filter(Version.plataforma == plataforma, Version.activa.is_(True)).all()
    return max(filas, key=lambda fila: clave(fila.version), default=None)


def ultimas(db: Session) -> dict[str, Version | None]:
    return {plataforma: ultima(db, plataforma) for plataforma in PLATAFORMAS}


def ruta(fila: Version) -> Path:
    return settings.releases_dir / fila.archivo


def sin_publicar(db: Session) -> list[dict]:
    """Archivos copiados a la carpeta de versiones que todavía no se publicaron."""
    usados = {fila.archivo for fila in db.query(Version).all()}
    if not settings.releases_dir.is_dir():
        return []
    return [
        {"archivo": archivo.name, "tamano": archivo.stat().st_size}
        for archivo in sorted(settings.releases_dir.iterdir())
        if archivo.is_file() and archivo.name not in usados and not archivo.name.startswith(".")
    ]


def _sha256(archivo: Path) -> str:
    digest = hashlib.sha256()
    with archivo.open("rb") as fh:
        for bloque in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(bloque)
    return digest.hexdigest()


def publicar(db: Session, archivo: str, version: str, plataforma: str, notas: str = "") -> Version:
    version = (version or "").strip()
    if not VERSION_RE.match(version):
        raise ErrorUsuario("Versión: números separados por punto, por ejemplo 0.6.0")
    if plataforma not in PLATAFORMAS:
        raise ErrorUsuario("Plataforma inválida")
    nombre = Path(archivo or "").name
    camino = settings.releases_dir / nombre
    if not nombre or nombre != archivo or not camino.is_file():
        raise ErrorUsuario("El archivo no está en la carpeta de versiones")
    if db.query(Version).filter(Version.archivo == nombre).one_or_none():
        raise ErrorUsuario("Ese archivo ya está publicado")
    if db.query(Version).filter(Version.version == version, Version.plataforma == plataforma).one_or_none():
        raise ErrorUsuario(f"Ya hay una versión {version} para {PLATAFORMAS[plataforma]}")
    fila = Version(
        version=version,
        plataforma=plataforma,
        archivo=nombre,
        tamano=camino.stat().st_size,
        sha256=_sha256(camino),
        notas=(notas or "").strip(),
    )
    db.add(fila)
    db.commit()
    return fila
