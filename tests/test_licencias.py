"""Licencias de la desktop: el portal las firma y las manda al vincular y en /api/v1/estado."""

import base64
import json
import re
from datetime import date, timedelta

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from portal.config import settings
from tests.test_portal import _ingresar, _vincular, cliente  # noqa: F401 - fixture

SEMILLA = bytes(range(32))
PUBLICA = Ed25519PrivateKey.from_private_bytes(SEMILLA).public_key()


@pytest.fixture(autouse=True)
def clave(monkeypatch):
    monkeypatch.setattr(settings, "licencia_clave_privada", SEMILLA.hex())


def _abrir(token: str) -> dict:
    """Como la desktop (papa_field/licencia.py): verifica la firma y devuelve el contenido."""
    cuerpo, firma = (base64.urlsafe_b64decode(parte + "=" * (-len(parte) % 4)) for parte in token.split("."))
    PUBLICA.verify(firma, cuerpo)
    return json.loads(cuerpo)


def _estado(c, token: str) -> dict:
    return c.post("/api/v1/estado", json={"version": "0.9.7"}, headers={"Authorization": f"Bearer {token}"}).json()


def _alta(c, csrf: str, username: str = "ana") -> str:
    c.post("/admin/usuarios", data={"username": username, "password": "clave-segura", "rol": "usuario", "csrf": csrf})
    return re.search(rf'/admin/usuarios/(\d+)">{username}', c.get("/admin/usuarios").text).group(1)


def _editar(c, csrf: str, usuario_id: str, **licencia) -> None:
    c.post(f"/admin/usuarios/{usuario_id}", data={"rol": "usuario", "activo": "si", "csrf": csrf, **licencia})


def test_el_admin_inicial_tiene_licencia_sin_vencimiento(cliente):
    r, instalacion = _vincular(cliente)
    contenido = _abrir(r.json()["licencia"])
    assert contenido["instalacion"] == instalacion and contenido["usuario"] == "admin" and contenido["hasta"] is None
    firma = r.json()["licencia"].split(".")[1]
    with pytest.raises(InvalidSignature):
        _abrir(base64.urlsafe_b64encode(json.dumps({**contenido, "hasta": "2099-01-01"}).encode()).decode() + "." + firma)


def test_sin_licencia_va_null_y_el_admin_la_da_y_la_saca(cliente):
    csrf = _ingresar(cliente)
    usuario_id = _alta(cliente, csrf)
    assert "Prueba" in cliente.get("/admin/usuarios").text
    r, instalacion = _vincular(cliente, usuario="ana", password="clave-segura")
    assert r.json()["licencia"] is None
    token = r.json()["token"]

    vence = (date.today() + timedelta(days=90)).isoformat()
    _editar(cliente, csrf, usuario_id, licencia="si", licencia_hasta=vence)
    contenido = _abrir(_estado(cliente, token)["licencia"])
    assert (contenido["instalacion"], contenido["usuario"], contenido["hasta"]) == (instalacion, "ana", vence)
    assert "Hasta " in cliente.get("/admin/usuarios").text

    _editar(cliente, csrf, usuario_id, licencia="si", licencia_hasta="")
    assert _abrir(_estado(cliente, token)["licencia"])["hasta"] is None
    assert "Sin vencimiento" in cliente.get("/admin/usuarios").text

    _editar(cliente, csrf, usuario_id, licencia="no", licencia_hasta=vence)
    assert _estado(cliente, token)["licencia"] is None

    r = cliente.post(
        f"/admin/usuarios/{usuario_id}",
        data={"rol": "usuario", "activo": "si", "licencia": "si", "licencia_hasta": "mañana", "csrf": csrf},
    )
    assert "inválida" in r.text


def test_sin_clave_no_se_manda_la_licencia(cliente, monkeypatch):
    """La desktop deja la que tiene: no se le borra a nadie por un .env incompleto."""
    monkeypatch.setattr(settings, "licencia_clave_privada", "")
    r, _ = _vincular(cliente)
    assert "licencia" not in r.json()
    assert "licencia" not in _estado(cliente, r.json()["token"])
