"""Avisos al administrador cuando llega algo que merece mirarse: un error nuevo (o uno que se reabre) y
un cosido con alertas o fallido. Sin esto, uno se entera solo si entra al portal.

Es opcional: sin configurar no manda nada. AVISOS_TELEGRAM_TOKEN + AVISOS_TELEGRAM_CHAT (un bot de
Telegram) y/o AVISOS_WEBHOOK_URL (Slack, Discord o cualquier servicio que reciba un POST con JSON;
va el texto en "text" y en "content"). Un aviso nunca frena ni rompe la respuesta a la desktop.
"""

from __future__ import annotations

import json
import logging
import threading
import urllib.request

from portal.config import settings

log = logging.getLogger("portal.avisos")
MAX_LINEAS = 8
SINCRONO = False  # los tests esperan el envío


def configurado() -> bool:
    return bool(settings.avisos_webhook_url or (settings.avisos_telegram_token and settings.avisos_telegram_chat))


def _post(url: str, cuerpo: dict) -> None:
    pedido = urllib.request.Request(
        url, data=json.dumps(cuerpo).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST"
    )
    with urllib.request.urlopen(pedido, timeout=10) as respuesta:  # noqa: S310 - la URL la pone el administrador
        respuesta.read()


def _enviar(texto: str) -> None:
    destinos = []
    if settings.avisos_telegram_token and settings.avisos_telegram_chat:
        destinos.append(
            (
                f"https://api.telegram.org/bot{settings.avisos_telegram_token}/sendMessage",
                {"chat_id": settings.avisos_telegram_chat, "text": texto},
            )
        )
    if settings.avisos_webhook_url:
        destinos.append((settings.avisos_webhook_url, {"text": texto, "content": texto}))
    for url, cuerpo in destinos:
        try:
            _post(url, cuerpo)
        except Exception:  # noqa: BLE001 - un aviso que falla no rompe nada
            # Sin la URL en el registro: lleva el token del bot.
            log.warning("No se pudo mandar el aviso", exc_info=False)


def notificar(lineas: list[str]) -> None:
    """Un solo mensaje con todo lo que llegó en este envío, en segundo plano."""
    if not lineas or not configurado():
        return
    texto = "Papa Field:\n" + "\n".join(f"• {linea}" for linea in lineas[:MAX_LINEAS])
    if len(lineas) > MAX_LINEAS:
        texto += f"\n… y {len(lineas) - MAX_LINEAS} más"
    if SINCRONO:
        _enviar(texto)
    else:
        threading.Thread(target=_enviar, args=(texto,), daemon=True, name="aviso").start()
