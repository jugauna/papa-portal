"""Copia diaria de portal.db con la API de backup de SQLite, como la web hace con papa.db."""

from __future__ import annotations

import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

from portal.config import settings


def _ruta_base() -> Path | None:
    prefijo = "sqlite:///"
    if not settings.database_url.startswith(prefijo):
        return None
    return Path(settings.database_url[len(prefijo):])


def copiar() -> Path | None:
    base = _ruta_base()
    if base is None or not base.exists() or settings.backup_keep <= 0:
        return None
    settings.backup_dir.mkdir(parents=True, exist_ok=True)
    destino = settings.backup_dir / f"portal-{datetime.now():%Y%m%d-%H%M%S}.db"
    origen = sqlite3.connect(base)
    copia = sqlite3.connect(destino)
    try:
        origen.backup(copia)
    finally:
        copia.close()
        origen.close()
    copias = sorted(settings.backup_dir.glob("portal-*.db"))
    for vieja in copias[: -settings.backup_keep]:
        vieja.unlink(missing_ok=True)
    return destino


def _bucle() -> None:
    while True:
        try:
            copiar()
        except Exception as exc:  # noqa: BLE001  una copia fallida no tumba el portal
            print(f"No se pudo copiar la base: {exc}", flush=True)
        time.sleep(max(1, settings.backup_every_hours) * 3600)


def empezar() -> None:
    if settings.backup_keep > 0:
        threading.Thread(target=_bucle, name="copia-base", daemon=True).start()
