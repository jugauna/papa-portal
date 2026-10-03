import re
import uuid

import pytest
from fastapi.testclient import TestClient

from portal import auth, db
from portal.config import settings
from portal.main import app


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "releases_dir", tmp_path / "versiones")
    monkeypatch.setattr(settings, "backup_dir", tmp_path / "backups")
    monkeypatch.setattr(settings, "backup_keep", 0)
    monkeypatch.setattr(settings, "bootstrap_admin_password", "admin-1234")
    db.usar_base(f"sqlite:///{(tmp_path / 'portal.db').as_posix()}")
    auth._FALLOS.clear()
    with TestClient(app) as c:
        yield c


def _ingresar(c, usuario="admin", password="admin-1234"):
    r = c.post("/ingresar", data={"username": usuario, "password": password}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    return re.search(r'name="csrf" value="([0-9a-f]+)"', c.get("/").text).group(1)


def _instalador(nombre="PapaField-0.6.0-windows.zip", contenido=b"instalador"):
    (settings.releases_dir / nombre).write_bytes(contenido)
    return nombre


def _vincular(c, usuario="admin", password="admin-1234", version="0.5.0", instalacion=None):
    instalacion = instalacion or str(uuid.uuid4())
    r = c.post(
        "/api/v1/vincular",
        json={
            "usuario": usuario,
            "password": password,
            "instalacion_id": instalacion,
            "equipo": "YOGA",
            "plataforma": "windows",
            "sistema": "Windows 11",
            "version": version,
            "commit_web": "6e09271",
        },
    )
    return r, instalacion


def test_sin_sesion_va_a_ingresar(cliente):
    r = cliente.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/ingresar"
    assert cliente.get("/admin/usuarios", follow_redirects=False).headers["location"] == "/ingresar"


def test_admin_inicial_y_contrasena_incorrecta(cliente):
    r = cliente.post("/ingresar", data={"username": "admin", "password": "mal"}, follow_redirects=False)
    assert "error=" in r.headers["location"]
    _ingresar(cliente)
    assert "Instalaciones" in cliente.get("/").text


def test_bloqueo_por_intentos(cliente):
    for _ in range(auth.MAX_FALLOS):
        cliente.post("/ingresar", data={"username": "admin", "password": "mal"})
    r = cliente.post("/ingresar", data={"username": "admin", "password": "admin-1234"}, follow_redirects=False)
    assert "Demasiados" in r.headers["location"] or "Demasiados" in cliente.get(r.headers["location"]).text


def test_abm_de_usuarios(cliente):
    csrf = _ingresar(cliente)
    r = cliente.post("/admin/usuarios", data={"username": "Ana.Perez", "nombre": "Ana", "password": "clave-segura", "rol": "usuario", "csrf": csrf})
    assert "creado" in cliente.get(r.url).text
    pagina = cliente.get("/admin/usuarios").text
    usuario_id = re.search(r'/admin/usuarios/(\d+)">ana.perez', pagina).group(1)
    # Repetido.
    r = cliente.post("/admin/usuarios", data={"username": "ana.perez", "password": "clave-segura", "csrf": csrf})
    assert "Ya existe" in r.text
    # Sin CSRF no se acepta.
    assert cliente.post("/admin/usuarios", data={"username": "otro", "password": "clave-segura"}).status_code == 403
    # Modificación: desactivar.
    cliente.post(f"/admin/usuarios/{usuario_id}", data={"nombre": "Ana P.", "rol": "usuario", "activo": "no", "csrf": csrf})
    assert "Inactivo" in cliente.get("/admin/usuarios").text
    # Un usuario inactivo no ingresa.
    otro = TestClient(app)
    r = otro.post("/ingresar", data={"username": "ana.perez", "password": "clave-segura"}, follow_redirects=False)
    assert "error=" in r.headers["location"]
    # Baja: sin instalaciones se borra.
    cliente.post(f"/admin/usuarios/{usuario_id}/borrar", data={"csrf": csrf})
    assert "ana.perez" not in cliente.get("/admin/usuarios").text


def test_no_se_queda_sin_administradores(cliente):
    csrf = _ingresar(cliente)
    pagina = cliente.get("/admin/usuarios").text
    admin_id = re.search(r'/admin/usuarios/(\d+)">admin', pagina).group(1)
    r = cliente.post(f"/admin/usuarios/{admin_id}", data={"rol": "usuario", "activo": "si", "csrf": csrf})
    assert "al menos un administrador" in r.text
    r = cliente.post(f"/admin/usuarios/{admin_id}/borrar", data={"csrf": csrf})
    assert "propio usuario" in r.text


def test_usuario_comun_no_entra_a_administracion(cliente):
    csrf = _ingresar(cliente)
    cliente.post("/admin/usuarios", data={"username": "campo", "password": "clave-segura", "rol": "usuario", "csrf": csrf})
    comun = TestClient(app)
    _ingresar(comun, "campo", "clave-segura")
    assert comun.get("/admin/instalaciones").status_code == 403
    assert "Instalaciones" not in comun.get("/").text


def test_publicar_y_buscar_actualizacion(cliente):
    csrf = _ingresar(cliente)
    r, instalacion = _vincular(cliente)
    token = r.json()["token"]
    cabecera = {"Authorization": f"Bearer {token}"}
    datos = {"plataforma": "windows", "version": "0.5.0", "equipo": "YOGA"}
    assert cliente.post("/api/v1/estado", json=datos, headers=cabecera).json()["hay_nueva"] is False

    nombre = _instalador()
    assert nombre in cliente.get("/admin/versiones").text
    r = cliente.post("/admin/versiones", data={"archivo": nombre, "version": "0.6.0", "plataforma": "windows", "notas": "Depósito nuevo", "csrf": csrf})
    assert "Publicada 0.6.0" in r.text
    # Archivo fuera de la carpeta: rechazado.
    r = cliente.post("/admin/versiones", data={"archivo": "../portal.db", "version": "0.7.0", "plataforma": "windows", "csrf": csrf})
    assert "no está en la carpeta" in r.text

    estado = cliente.post("/api/v1/estado", json=datos, headers=cabecera).json()
    assert estado["hay_nueva"] is True and estado["ultima"]["version"] == "0.6.0"
    archivo = cliente.get(estado["ultima"]["url"], headers=cabecera)
    assert archivo.content == b"instalador"
    assert cliente.get(estado["ultima"]["url"]).status_code == 401

    # Ya actualizada.
    datos["version"] = "0.6.0"
    assert cliente.post("/api/v1/estado", json=datos, headers=cabecera).json()["hay_nueva"] is False
    # Descarga desde el navegador.
    assert cliente.get(f"/descargas/{estado['ultima']['id']}").content == b"instalador"
    assert "0.6.0" in cliente.get("/").text


def test_tablero_de_instalaciones(cliente):
    csrf = _ingresar(cliente)
    cliente.post("/admin/versiones", data={"archivo": _instalador(), "version": "0.6.0", "plataforma": "windows", "csrf": csrf})
    _vincular(cliente, version="0.5.0")
    pagina = cliente.get("/admin/instalaciones").text
    assert "YOGA" in pagina and "Desactualizada" in pagina and "6e09271" in pagina


def test_revocar_instalacion_y_usuario_inactivo(cliente):
    csrf = _ingresar(cliente)
    r, instalacion = _vincular(cliente)
    cabecera = {"Authorization": f"Bearer {r.json()['token']}"}
    cliente.post(f"/admin/instalaciones/{instalacion}/revocar", data={"csrf": csrf})
    assert cliente.post("/api/v1/estado", json={}, headers=cabecera).status_code == 401
    # Volver a ingresar desde la desktop la habilita con un token nuevo.
    r, _ = _vincular(cliente, instalacion=instalacion)
    assert cliente.post("/api/v1/estado", json={}, headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200
    assert cliente.post("/api/v1/estado", json={}, headers=cabecera).status_code == 401


def test_vincular_con_datos_invalidos(cliente):
    r, _ = _vincular(cliente, password="mal")
    assert r.status_code == 401
    r, _ = _vincular(cliente, instalacion="no-es-uuid")
    assert r.status_code == 422


TRAZA = '''Traceback (most recent call last):
  File "C:\\Users\\ana\\AppData\\Local\\Programs\\Papa Field\\_internal\\papa_field\\espacio.py", line {n}, in refrescar_mapa
    zonas = [
  File "C:\\Users\\ana\\AppData\\Local\\Programs\\Papa Field\\_internal\\papa_field\\visor.py", line 12, in set_zonas
    self._pedir()
KeyError: 'role'
'''


def test_errores_se_agrupan_y_se_reabren(cliente):
    csrf = _ingresar(cliente)
    r, _ = _vincular(cliente)
    cabecera = {"Authorization": f"Bearer {r.json()['token']}"}
    error = {"tipo": "KeyError", "mensaje": "'role'", "version": "0.5.0", "ocurrido": "2026-10-03T12:00:00+00:00"}
    # Misma falla con otra línea (otra versión) → mismo grupo.
    lote = [dict(error, traza=TRAZA.format(n=310)), dict(error, traza=TRAZA.format(n=322))]
    assert cliente.post("/api/v1/errores", json={"errores": lote}, headers=cabecera).json() == {"guardados": 2}
    pagina = cliente.get("/admin/errores").text
    huella = re.search(r'/admin/errores/([0-9a-f]{40})', pagina).group(1)
    assert pagina.count(f"/admin/errores/{huella}") == 1 and ">2<" in pagina

    cliente.post(f"/admin/errores/{huella}/estado", data={"estado": "corregido", "corregido_en": "0.6.0", "csrf": csrf})
    assert "No hay errores abiertos" in cliente.get("/admin/errores").text
    # En una versión vieja no reabre; en la que lo corregía sí.
    cliente.post("/api/v1/errores", json={"errores": [dict(error, traza=TRAZA.format(n=1))]}, headers=cabecera)
    assert "No hay errores abiertos" in cliente.get("/admin/errores").text
    cliente.post("/api/v1/errores", json={"errores": [dict(error, version="0.6.0", traza=TRAZA.format(n=1))]}, headers=cabecera)
    assert huella in cliente.get("/admin/errores").text
    detalle = cliente.get(f"/admin/errores/{huella}").text
    assert "KeyError" in detalle and "YOGA" in detalle


def test_errores_sin_token(cliente):
    assert cliente.post("/api/v1/errores", json={"errores": []}).status_code == 401


def test_cabeceras_de_seguridad(cliente):
    r = cliente.get("/ingresar")
    assert r.headers["x-frame-options"] == "DENY" and r.headers["x-content-type-options"] == "nosniff"
    assert cliente.get("/docs").status_code == 404
