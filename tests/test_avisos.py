"""Avisos al administrador: un error nuevo, uno que se reabre y un cosido con alertas o fallido."""

import pytest

from portal import avisos, db as base
from portal.config import settings
from portal.models import GrupoError
from tests.test_portal import _vincular, cliente  # noqa: F401 - fixture


@pytest.fixture
def mandados(monkeypatch):
    enviados = []
    monkeypatch.setattr(avisos, "SINCRONO", True)
    monkeypatch.setattr(avisos, "_post", lambda url, cuerpo: enviados.append((url, cuerpo)))
    monkeypatch.setattr(settings, "avisos_webhook_url", "https://hooks.test/aviso")
    monkeypatch.setattr(settings, "avisos_telegram_token", "")
    return enviados


def _cabecera(c):
    r, _ = _vincular(c)
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _error(version="0.12.0", mensaje="falló algo"):
    return {"tipo": "ValueError", "mensaje": mensaje, "version": version, "traza": 'File "a.py", line 3, in f\nValueError: x'}


def test_un_error_nuevo_avisa_una_vez_y_uno_reabierto_vuelve_a_avisar(cliente, mandados):
    cabecera = _cabecera(cliente)
    cliente.post("/api/v1/errores", json={"errores": [_error()]}, headers=cabecera)
    assert len(mandados) == 1
    url, cuerpo = mandados[0]
    assert url == "https://hooks.test/aviso" and "Error nuevo en 0.12.0" in cuerpo["text"] and cuerpo["content"] == cuerpo["text"]
    # El mismo error otra vez ya no es noticia.
    cliente.post("/api/v1/errores", json={"errores": [_error()]}, headers=cabecera)
    assert len(mandados) == 1
    # Corregido en 0.12.0 y vuelve a pasar en 0.12.0: se reabre y avisa.
    sesion = base.SessionLocal()
    sesion.query(GrupoError).update({"estado": "corregido", "corregido_en": "0.12.0"})
    sesion.commit()
    sesion.close()
    cliente.post("/api/v1/errores", json={"errores": [_error()]}, headers=cabecera)
    assert len(mandados) == 2 and "reabierto" in mandados[1][1]["text"]


def test_un_cosido_fallido_o_con_alertas_avisa_y_uno_sano_no(cliente, mandados):
    cabecera = _cabecera(cliente)
    sano = {"resultado": "ok", "sensor": "rgb", "fotos": 100, "ubicadas": 100, "alertas": []}
    cliente.post("/api/v1/cosidos", json={"cosidos": [sano]}, headers=cabecera)
    assert mandados == []
    roto = {**sano, "sensor": "ms", "ubicadas": 50, "alertas": ["Solo se ubicaron 50 de 100 fotos"]}
    fallo = {"resultado": "fallo", "sensor": "rgb", "mensaje": "Surco se cerró sin terminar", "version": "0.12.0"}
    cliente.post("/api/v1/cosidos", json={"cosidos": [roto, fallo]}, headers=cabecera)
    assert len(mandados) == 1  # un solo mensaje con las dos novedades
    texto = mandados[0][1]["text"]
    assert "Cosido multiespectral con alertas" in texto and "Solo se ubicaron 50 de 100" in texto and "Cosido RGB fallido" in texto


def test_sin_configurar_no_manda_nada_y_un_aviso_que_falla_no_rompe(cliente, monkeypatch, mandados):
    cabecera = _cabecera(cliente)
    monkeypatch.setattr(settings, "avisos_webhook_url", "")
    cliente.post("/api/v1/errores", json={"errores": [_error(mensaje="uno")]}, headers=cabecera)
    assert mandados == []
    monkeypatch.setattr(settings, "avisos_webhook_url", "https://hooks.test/aviso")

    def roto(_url, _cuerpo):
        raise OSError("sin red")

    monkeypatch.setattr(avisos, "_post", roto)
    r = cliente.post("/api/v1/errores", json={"errores": [_error(mensaje="otro distinto", version="0.12.1")]}, headers=cabecera)
    assert r.status_code == 200 and r.json() == {"guardados": 1}


def test_telegram_va_al_bot_con_el_chat(cliente, monkeypatch, mandados):
    monkeypatch.setattr(settings, "avisos_webhook_url", "")
    monkeypatch.setattr(settings, "avisos_telegram_token", "123:ABC")
    monkeypatch.setattr(settings, "avisos_telegram_chat", "-100200")
    cliente.post("/api/v1/errores", json={"errores": [_error(mensaje="telegram")]}, headers=_cabecera(cliente))
    (url, cuerpo), = mandados
    assert url == "https://api.telegram.org/bot123:ABC/sendMessage" and cuerpo["chat_id"] == "-100200"
