"""Informes de cosido de las desktops: se guardan, se limpian y se ven en Administración → Cosidos."""

import re

from tests.test_portal import _ingresar, _vincular, cliente  # noqa: F401 - fixture


def _enviar(c, token: str, *informes):
    return c.post("/api/v1/cosidos", json={"cosidos": list(informes)}, headers={"Authorization": f"Bearer {token}"})


BIEN = {
    "resultado": "ok", "sensor": "ms", "preset": "rapido", "fotos": 1690, "ubicadas": 1690, "puntos": 1628462,
    "resolucion_cm": 7.9, "segundos": 2016, "alertas": [], "version": "0.12.0", "ocurrido": "2026-10-19T02:00:00+00:00",
    "etapas": [["puntos SIFT", 496.7], ["georreferencia (1690 fotos con posición, escala 1.001)", 0.2]],
}
ROTO = {
    **BIEN, "ubicadas": 700, "alertas": ["Solo se ubicaron 700 de 1690 fotos", "Escala de la georreferencia atípica (1.380)"],
}
FALLO = {
    "resultado": "fallo", "sensor": "rgb", "fotos": 300, "mensaje": "Surco se cerró sin terminar", "version": "0.12.0",
    "cola": "I2026 ... Feature extraction\nTraceback ...", "ocurrido": "2026-10-19T03:00:00+00:00",
}


def test_el_portal_guarda_los_informes_y_el_admin_los_ve(cliente):
    r, _ = _vincular(cliente)
    token = r.json()["token"]
    assert _enviar(cliente, token, BIEN, ROTO, FALLO).json() == {"guardados": 3}
    _ingresar(cliente)

    # Por defecto, solo lo que merece mirarse: el que salió bien no aparece.
    pagina = cliente.get("/admin/cosidos").text
    assert "700 / 1690" in pagina and "2 alertas" in pagina and "Falló" in pagina
    assert "1690 / 1690" not in pagina
    assert "1690 / 1690" in cliente.get("/admin/cosidos?filtro=todos").text
    fallidos = cliente.get("/admin/cosidos?filtro=fallos").text
    assert "Falló" in fallidos and "700 / 1690" not in fallidos

    # El detalle muestra las alertas, las etapas y el final del registro.
    enlaces = re.findall(r'/admin/cosidos/(\d+)', cliente.get("/admin/cosidos?filtro=todos").text)
    detalles = [cliente.get(f"/admin/cosidos/{i}").text for i in enlaces]
    assert any("Escala de la georreferencia atípica (1.380)" in d for d in detalles)
    assert any("puntos SIFT" in d and "496.7" in d for d in detalles)
    assert any("Final del registro de Surco" in d and "Feature extraction" in d for d in detalles)
    assert cliente.get("/admin/cosidos/99999").status_code == 404


def test_informes_con_datos_raros_no_rompen_el_portal(cliente):
    r, _ = _vincular(cliente)
    token = r.json()["token"]
    raro = {"resultado": "otro", "fotos": "mucho", "ubicadas": None, "etapas": "no es lista", "alertas": [1, None],
            "ocurrido": "ayer", "segundos": -5, "resolucion_cm": "x"}
    assert _enviar(cliente, token, raro).json() == {"guardados": 1}
    _ingresar(cliente)
    assert "Falló" in cliente.get("/admin/cosidos?filtro=todos").text
    # Sin token o con demasiados por envío, no se acepta.
    assert cliente.post("/api/v1/cosidos", json={"cosidos": [BIEN]}).status_code == 401
    assert _enviar(cliente, token, *[BIEN] * 11).status_code == 422


def test_solo_el_administrador_ve_los_cosidos(cliente):
    csrf = _ingresar(cliente)
    cliente.post("/admin/usuarios", data={"username": "ana", "password": "clave-segura", "rol": "usuario", "csrf": csrf})
    from fastapi.testclient import TestClient

    from portal.main import app

    otro = TestClient(app)
    otro.post("/ingresar", data={"username": "ana", "password": "clave-segura"})
    assert otro.get("/admin/cosidos", follow_redirects=False).status_code == 403
    assert otro.get("/admin/cosidos/1", follow_redirects=False).status_code == 403
