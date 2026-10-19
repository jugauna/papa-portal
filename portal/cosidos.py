"""Informes de cosido que mandan las desktops: cómo terminó cada cosido, no solo si falló.

Un mosaico roto no lanza ninguna excepción (el de ruta 2 con tres baterías el 13/10/2026), así que
no llega a Errores. La desktop manda el resumen de etapas y sus alertas (pocas fotos ubicadas, muchas
devueltas al GPS, escala rara) y, si falló, el final de surco.log. Sin rutas, proyectos ni fotos.
"""

from __future__ import annotations

import json
from datetime import datetime

from sqlalchemy.orm import Session

from portal import avisos
from portal.auth import como_utc
from portal.models import Cosido, Instalacion, ahora

MAX_POR_ENVIO = 10
MAX_GUARDADOS = 2000
RESULTADOS = ("ok", "fallo")


def _texto(valor, largo: int) -> str:
    return str(valor or "")[:largo]


def _entero(valor) -> int:
    try:
        return max(0, int(valor))
    except (TypeError, ValueError):
        return 0


def _decimal(valor) -> float:
    try:
        return max(0.0, float(valor))
    except (TypeError, ValueError):
        return 0.0


def _fecha(valor) -> datetime:
    try:
        return como_utc(datetime.fromisoformat(str(valor))) or ahora()
    except ValueError:
        return ahora()


def _etapas(valor) -> list[list]:
    salida = []
    for fila in valor if isinstance(valor, list) else []:
        if isinstance(fila, (list, tuple)) and len(fila) == 2:
            salida.append([_texto(fila[0], 300), round(_decimal(fila[1]), 1)])
    return salida[:40]


def _alertas(valor) -> list[str]:
    return [_texto(a, 300) for a in (valor if isinstance(valor, list) else [])][:10]


def registrar(db: Session, instalacion: Instalacion, informes: list[dict]) -> int:
    guardados = 0
    para_avisar: list[str] = []
    equipo = instalacion.equipo or instalacion.id[:8]
    for informe in informes[:MAX_POR_ENVIO]:
        resultado = informe.get("resultado")
        sensor = "multiespectral" if informe.get("sensor") == "ms" else "RGB"
        if resultado != "ok":
            para_avisar.append(f"Cosido {sensor} fallido ({equipo}, {_texto(informe.get('version'), 40) or '?'}): {_texto(informe.get('mensaje'), 150)}")
        elif _alertas(informe.get("alertas")):
            para_avisar.append(f"Cosido {sensor} con alertas ({equipo}): " + "; ".join(_alertas(informe.get("alertas"))))
        db.add(
            Cosido(
                instalacion_id=instalacion.id,
                version=_texto(informe.get("version") or instalacion.version, 40),
                ocurrido=_fecha(informe.get("ocurrido")),
                sensor=_texto(informe.get("sensor"), 20),
                preset=_texto(informe.get("preset"), 20),
                resultado=resultado if resultado in RESULTADOS else "fallo",
                fotos=_entero(informe.get("fotos")),
                ubicadas=_entero(informe.get("ubicadas")),
                puntos=_entero(informe.get("puntos")),
                resolucion_cm=_decimal(informe.get("resolucion_cm")),
                segundos=_entero(informe.get("segundos")),
                etapas=json.dumps(_etapas(informe.get("etapas")), ensure_ascii=False),
                alertas=json.dumps(_alertas(informe.get("alertas")), ensure_ascii=False),
                mensaje=_texto(informe.get("mensaje"), 2000),
                cola=_texto(informe.get("cola"), 20000),
            )
        )
        guardados += 1
    db.commit()
    avisos.notificar(para_avisar)
    sobran = db.query(Cosido).count() - MAX_GUARDADOS
    if sobran > 0:
        viejos = db.query(Cosido.id).order_by(Cosido.ocurrido).limit(sobran).all()
        db.query(Cosido).filter(Cosido.id.in_([v[0] for v in viejos])).delete(synchronize_session=False)
        db.commit()
    return guardados


def con_atencion(fila: Cosido) -> bool:
    return fila.resultado == "fallo" or bool(json.loads(fila.alertas or "[]"))
