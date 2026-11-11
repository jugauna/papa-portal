"""Portal de Papa Field: descargas, actualizaciones, instalaciones y errores.

Páginas con sesión de navegador (cookie) para las personas, y /api/v1 con el token de cada
instalación para las desktops.
"""

from __future__ import annotations

import json
import re
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, Form, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from portal import auth, backup, cosidos, errores, licencias, versiones
from portal.auth import COOKIE, ErrorUsuario
from portal.config import settings
from portal.db import get_db, init_db
from portal.models import Cosido, GrupoError, Instalacion, Usuario, Version, ahora

AQUI = Path(__file__).resolve().parent
ART = timezone(timedelta(hours=-3))
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


@asynccontextmanager
async def _vida(_app: FastAPI):
    init_db()
    backup.empezar()
    yield


app = FastAPI(title="Portal Papa Field", lifespan=_vida, docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=AQUI / "static"), name="static")
plantillas = Jinja2Templates(directory=AQUI / "templates")


@app.middleware("http")
async def _cabeceras(request: Request, call_next):
    respuesta = await call_next(request)
    respuesta.headers["X-Frame-Options"] = "DENY"
    respuesta.headers["X-Content-Type-Options"] = "nosniff"
    respuesta.headers["Referrer-Policy"] = "same-origin"
    return respuesta


# --- formato para las plantillas -----------------------------------------------------------


def _fecha(valor: datetime | None) -> str:
    valor = auth.como_utc(valor)
    return valor.astimezone(ART).strftime("%d/%m/%Y %H:%M") if valor else "—"


def _hace(valor: datetime | None) -> str:
    valor = auth.como_utc(valor)
    if not valor:
        return "nunca"
    segundos = (ahora() - valor).total_seconds()
    if segundos < 3600:
        return "hace un rato"
    if segundos < 86400:
        return f"hace {int(segundos // 3600)} h"
    dias = int(segundos // 86400)
    return "hace 1 día" if dias == 1 else f"hace {dias} días"


def _bytes(valor: int) -> str:
    for unidad in ("B", "KB", "MB", "GB"):
        if valor < 1024 or unidad == "GB":
            return f"{valor:.0f} {unidad}" if unidad in ("B", "KB") else f"{valor:.1f} {unidad}"
        valor /= 1024
    return f"{valor} B"


plantillas.env.filters["fecha"] = _fecha
plantillas.env.filters["hace"] = _hace
plantillas.env.filters["bytes"] = _bytes
plantillas.env.globals["PLATAFORMAS"] = versiones.PLATAFORMAS
plantillas.env.globals["licencia"] = licencias.texto
plantillas.env.globals["alertas_de"] = lambda fila: json.loads(fila.alertas or "[]")
# Cloudflare guarda /static 4 horas: la versión en la URL hace que un cambio de estilo se vea al instante.
plantillas.env.globals["estilo_v"] = int((AQUI / "static" / "estilo.css").stat().st_mtime)


# --- sesión del navegador ------------------------------------------------------------------


class _AIngresar(Exception):
    pass


@app.exception_handler(_AIngresar)
async def _a_ingresar(_request: Request, _exc: _AIngresar):
    return RedirectResponse("/ingresar", status_code=303)


def _ip(request: Request) -> str:
    return request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "")


def persona(request: Request, db: Session = Depends(get_db)) -> Usuario:
    usuario = auth.usuario_de_sesion(db, request.cookies.get(COOKIE))
    if not usuario:
        raise _AIngresar()
    return usuario


def admin(usuario: Usuario = Depends(persona)) -> Usuario:
    if usuario.rol != "admin":
        raise HTTPException(status_code=403, detail="Solo administradores")
    return usuario


def _pagina(request: Request, nombre: str, usuario: Usuario | None = None, **contexto):
    token = request.cookies.get(COOKIE)
    return plantillas.TemplateResponse(
        request,
        nombre,
        {
            "usuario": usuario,
            "csrf": auth.csrf(token) if token else "",
            "ok": request.query_params.get("ok", ""),
            "error": request.query_params.get("error", ""),
            **contexto,
        },
    )


def _volver(destino: str, ok: str = "", error: str = "") -> RedirectResponse:
    extra = f"?ok={quote(ok)}" if ok else f"?error={quote(error)}" if error else ""
    return RedirectResponse(destino + extra, status_code=303)


def _verificar_csrf(request: Request, enviado: str) -> None:
    if not auth.csrf_valido(request.cookies.get(COOKIE), enviado):
        raise HTTPException(status_code=403, detail="El formulario venció. Recargá la página.")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    """El mismo ícono que la app (instalador/icono.py de Papa Field): lo piden los navegadores."""
    return FileResponse(AQUI / "static" / "favicon.ico", media_type="image/x-icon")


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/ingresar")
def ver_ingresar(request: Request):
    return _pagina(request, "ingresar.html")


@app.post("/ingresar")
def ingresar(request: Request, username: str = Form(""), password: str = Form(""), db: Session = Depends(get_db)):
    try:
        usuario = auth.autenticar(db, username, password, _ip(request))
    except ErrorUsuario as exc:
        return _volver("/ingresar", error=str(exc))
    respuesta = RedirectResponse("/", status_code=303)
    respuesta.set_cookie(
        COOKIE,
        auth.crear_sesion(db, usuario),
        max_age=settings.session_days * 86400,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )
    return respuesta


@app.post("/salir")
def salir(request: Request, csrf: str = Form(""), db: Session = Depends(get_db)):
    _verificar_csrf(request, csrf)
    auth.cerrar_sesion(db, request.cookies.get(COOKIE))
    respuesta = RedirectResponse("/ingresar", status_code=303)
    respuesta.delete_cookie(COOKIE)
    return respuesta


# --- descargas -----------------------------------------------------------------------------


@app.get("/")
def inicio(request: Request, usuario: Usuario = Depends(persona), db: Session = Depends(get_db)):
    return _pagina(request, "descargas.html", usuario, ultimas=versiones.ultimas(db))


def _archivo(fila: Version | None) -> FileResponse:
    if not fila or not fila.activa or not versiones.ruta(fila).is_file():
        raise HTTPException(status_code=404, detail="Versión no disponible")
    return FileResponse(versiones.ruta(fila), filename=fila.archivo, media_type="application/octet-stream")


@app.get("/descargas/{version_id}")
def descargar(version_id: int, _usuario: Usuario = Depends(persona), db: Session = Depends(get_db)):
    return _archivo(db.get(Version, version_id))


# --- administración: instalaciones ---------------------------------------------------------


def _estado_instalacion(fila: Instalacion, ultimas: dict[str, Version | None]) -> tuple[str, str]:
    if fila.revocada:
        return "Revocada", "gris"
    if ahora() - auth.como_utc(fila.ultima_vez) > timedelta(days=settings.dias_sin_conexion):
        return "Sin conexión", "amarillo"
    ultima = ultimas.get(fila.plataforma)
    if ultima and versiones.mas_nueva(ultima.version, fila.version):
        return "Desactualizada", "rojo"
    return "Al día", "verde"


@app.get("/admin")
def ver_admin(_admin: Usuario = Depends(admin)):
    return RedirectResponse("/admin/instalaciones", status_code=303)


@app.get("/admin/instalaciones")
def ver_instalaciones(request: Request, usuario: Usuario = Depends(admin), db: Session = Depends(get_db)):
    ultimas = versiones.ultimas(db)
    filas = db.query(Instalacion).order_by(Instalacion.ultima_vez.desc()).all()
    abiertos = {
        instalacion_id: cantidad
        for instalacion_id, cantidad in db.execute(
            # Errores abiertos por instalación, para ver de un vistazo qué equipo tiene problemas.
            text(
                "SELECT e.instalacion_id, COUNT(*) FROM errores_eventos e "
                "JOIN errores_grupos g ON g.huella = e.huella WHERE g.estado = 'abierto' GROUP BY e.instalacion_id"
            )
        ).all()
    }
    instalaciones = [
        {"fila": fila, "estado": _estado_instalacion(fila, ultimas), "errores": abiertos.get(fila.id, 0)} for fila in filas
    ]
    resumen = {
        "total": len(filas),
        "al_dia": sum(1 for i in instalaciones if i["estado"][0] == "Al día"),
        "desactualizadas": sum(1 for i in instalaciones if i["estado"][0] == "Desactualizada"),
        "sin_conexion": sum(1 for i in instalaciones if i["estado"][0] == "Sin conexión"),
    }
    return _pagina(
        request, "instalaciones.html", usuario, instalaciones=instalaciones, ultimas=ultimas, resumen=resumen
    )


@app.post("/admin/instalaciones/{instalacion_id}/revocar")
def revocar(
    request: Request, instalacion_id: str, csrf: str = Form(""), _admin: Usuario = Depends(admin), db: Session = Depends(get_db)
):
    _verificar_csrf(request, csrf)
    fila = db.get(Instalacion, instalacion_id)
    if not fila:
        raise HTTPException(status_code=404)
    fila.revocada = not fila.revocada
    db.commit()
    texto = "Instalación revocada: tiene que volver a ingresar." if fila.revocada else "Instalación habilitada."
    return _volver("/admin/instalaciones", ok=texto)


# --- administración: usuarios (ABM) --------------------------------------------------------


@app.get("/admin/usuarios")
def ver_usuarios(request: Request, usuario: Usuario = Depends(admin), db: Session = Depends(get_db)):
    filas = db.query(Usuario).order_by(Usuario.username).all()
    return _pagina(request, "usuarios.html", usuario, usuarios=filas)


@app.post("/admin/usuarios")
def alta_usuario(
    request: Request,
    username: str = Form(""),
    nombre: str = Form(""),
    password: str = Form(""),
    rol: str = Form("usuario"),
    csrf: str = Form(""),
    _admin: Usuario = Depends(admin),
    db: Session = Depends(get_db),
):
    _verificar_csrf(request, csrf)
    try:
        nuevo = auth.crear_usuario(db, username, password, rol=rol, nombre=nombre)
    except ErrorUsuario as exc:
        return _volver("/admin/usuarios", error=str(exc))
    return _volver("/admin/usuarios", ok=f"Usuario {nuevo.username} creado.")


@app.get("/admin/usuarios/{usuario_id}")
def ver_usuario(request: Request, usuario_id: int, usuario: Usuario = Depends(admin), db: Session = Depends(get_db)):
    fila = db.get(Usuario, usuario_id)
    if not fila:
        raise HTTPException(status_code=404)
    return _pagina(request, "usuario.html", usuario, fila=fila)


@app.post("/admin/usuarios/{usuario_id}")
def modificar_usuario(
    request: Request,
    usuario_id: int,
    nombre: str = Form(""),
    rol: str = Form("usuario"),
    activo: str = Form(""),
    password: str = Form(""),
    licencia: str = Form("no"),
    licencia_hasta: str = Form(""),
    csrf: str = Form(""),
    yo: Usuario = Depends(admin),
    db: Session = Depends(get_db),
):
    _verificar_csrf(request, csrf)
    fila = db.get(Usuario, usuario_id)
    if not fila:
        raise HTTPException(status_code=404)
    destino = f"/admin/usuarios/{usuario_id}"
    try:
        hasta = date.fromisoformat(licencia_hasta) if licencia == "si" and licencia_hasta.strip() else None
    except ValueError:
        return _volver(destino, error="Fecha de la licencia inválida")
    activo_nuevo = activo == "si"
    if rol not in auth.ROLES:
        return _volver(destino, error="Rol inválido")
    deja_de_ser_admin = fila.rol == "admin" and fila.activo and (rol != "admin" or not activo_nuevo)
    if deja_de_ser_admin and auth.admins_activos(db) <= 1:
        return _volver(destino, error="Tiene que quedar al menos un administrador activo.")
    if fila.id == yo.id and not activo_nuevo:
        return _volver(destino, error="No podés desactivar tu propio usuario.")
    try:
        if password:
            fila.password_hash = auth.hash_password(auth.validar_password(password))
    except ErrorUsuario as exc:
        return _volver(destino, error=str(exc))
    fila.nombre = nombre.strip()[:120]
    fila.rol = rol
    fila.activo = activo_nuevo
    fila.licencia = licencia == "si"
    fila.licencia_hasta = hasta
    db.commit()
    if password or not activo_nuevo:
        # Contraseña nueva o baja: se cierran sus sesiones del navegador (no la de quien edita).
        if fila.id != yo.id:
            auth.cerrar_sesiones_de(db, fila)
    return _volver(destino, ok="Cambios guardados.")


@app.post("/admin/usuarios/{usuario_id}/borrar")
def borrar_usuario(
    request: Request, usuario_id: int, csrf: str = Form(""), yo: Usuario = Depends(admin), db: Session = Depends(get_db)
):
    _verificar_csrf(request, csrf)
    fila = db.get(Usuario, usuario_id)
    if not fila:
        raise HTTPException(status_code=404)
    destino = f"/admin/usuarios/{usuario_id}"
    if fila.id == yo.id:
        return _volver(destino, error="No podés borrar tu propio usuario.")
    if fila.rol == "admin" and fila.activo and auth.admins_activos(db) <= 1:
        return _volver(destino, error="Tiene que quedar al menos un administrador activo.")
    if fila.instalaciones:
        # Las instalaciones y sus errores quedan en el historial: se desactiva en vez de borrar.
        fila.activo = False
        db.commit()
        auth.cerrar_sesiones_de(db, fila)
        return _volver("/admin/usuarios", ok=f"{fila.username} tiene instalaciones: quedó desactivado.")
    db.delete(fila)
    db.commit()
    return _volver("/admin/usuarios", ok=f"Usuario {fila.username} borrado.")


# --- administración: versiones -------------------------------------------------------------


@app.get("/admin/versiones")
def ver_versiones(request: Request, usuario: Usuario = Depends(admin), db: Session = Depends(get_db)):
    filas = db.query(Version).order_by(Version.publicada.desc()).all()
    filas.sort(key=lambda fila: (fila.plataforma, versiones.clave(fila.version)), reverse=True)
    return _pagina(
        request,
        "versiones.html",
        usuario,
        versiones=filas,
        ultimas=versiones.ultimas(db),
        sin_publicar=versiones.sin_publicar(db),
        carpeta=str(settings.releases_dir),
    )


@app.post("/admin/versiones")
def publicar_version(
    request: Request,
    archivo: str = Form(""),
    version: str = Form(""),
    plataforma: str = Form("windows"),
    notas: str = Form(""),
    csrf: str = Form(""),
    _admin: Usuario = Depends(admin),
    db: Session = Depends(get_db),
):
    _verificar_csrf(request, csrf)
    try:
        fila = versiones.publicar(db, archivo, version, plataforma, notas)
    except ErrorUsuario as exc:
        return _volver("/admin/versiones", error=str(exc))
    return _volver("/admin/versiones", ok=f"Publicada {fila.version} para {versiones.PLATAFORMAS[fila.plataforma]}.")


@app.post("/admin/versiones/{version_id}/activa")
def alternar_version(
    request: Request, version_id: int, csrf: str = Form(""), _admin: Usuario = Depends(admin), db: Session = Depends(get_db)
):
    _verificar_csrf(request, csrf)
    fila = db.get(Version, version_id)
    if not fila:
        raise HTTPException(status_code=404)
    fila.activa = not fila.activa
    db.commit()
    return _volver("/admin/versiones", ok=f"{fila.version} {'vuelve a ofrecerse' if fila.activa else 'retirada'}.")


# --- administración: errores ---------------------------------------------------------------


@app.get("/admin/errores")
def ver_errores(request: Request, estado: str = "abierto", usuario: Usuario = Depends(admin), db: Session = Depends(get_db)):
    consulta = db.query(GrupoError)
    if estado in ("abierto", "corregido"):
        consulta = consulta.filter(GrupoError.estado == estado)
    grupos = consulta.order_by(GrupoError.ultima_vez.desc()).all()
    return _pagina(request, "errores.html", usuario, grupos=grupos, estado=estado)


@app.get("/admin/errores/{huella}")
def ver_error(request: Request, huella: str, usuario: Usuario = Depends(admin), db: Session = Depends(get_db)):
    grupo = db.get(GrupoError, huella)
    if not grupo:
        raise HTTPException(status_code=404)
    equipos = len({evento.instalacion_id for evento in grupo.eventos})
    return _pagina(request, "error.html", usuario, grupo=grupo, eventos=grupo.eventos[:50], equipos=equipos)


@app.post("/admin/errores/{huella}/estado")
def cambiar_estado_error(
    request: Request,
    huella: str,
    estado: str = Form("abierto"),
    corregido_en: str = Form(""),
    csrf: str = Form(""),
    _admin: Usuario = Depends(admin),
    db: Session = Depends(get_db),
):
    _verificar_csrf(request, csrf)
    grupo = db.get(GrupoError, huella)
    if not grupo or estado not in ("abierto", "corregido"):
        raise HTTPException(status_code=404)
    destino = f"/admin/errores/{huella}"
    corregido_en = corregido_en.strip()
    if estado == "corregido" and corregido_en and not versiones.VERSION_RE.match(corregido_en):
        return _volver(destino, error="Versión: números separados por punto, por ejemplo 0.6.0")
    grupo.estado = estado
    grupo.corregido_en = corregido_en if estado == "corregido" else ""
    db.commit()
    return _volver(destino, ok="Marcado como corregido." if estado == "corregido" else "Reabierto.")


# --- administración: cosidos ---------------------------------------------------------------


@app.get("/admin/cosidos")
def ver_cosidos(request: Request, filtro: str = "atencion", usuario: Usuario = Depends(admin), db: Session = Depends(get_db)):
    consulta = db.query(Cosido)
    if filtro == "fallos":
        consulta = consulta.filter(Cosido.resultado == "fallo")
    elif filtro == "atencion":
        consulta = consulta.filter((Cosido.resultado == "fallo") | (Cosido.alertas != "[]"))
    else:
        filtro = "todos"
    filas = consulta.order_by(Cosido.ocurrido.desc()).limit(200).all()
    return _pagina(request, "cosidos.html", usuario, cosidos=filas, filtro=filtro)


@app.get("/admin/cosidos/{cosido_id}")
def ver_cosido(request: Request, cosido_id: int, usuario: Usuario = Depends(admin), db: Session = Depends(get_db)):
    fila = db.get(Cosido, cosido_id)
    if not fila:
        raise HTTPException(status_code=404)
    return _pagina(
        request, "cosido.html", usuario, fila=fila, etapas=json.loads(fila.etapas or "[]"), alertas=json.loads(fila.alertas or "[]")
    )


# --- API para las desktops -----------------------------------------------------------------


class DatosEquipo(BaseModel):
    equipo: str = Field("", max_length=120)
    plataforma: str = Field("windows", max_length=20)
    sistema: str = Field("", max_length=120)
    version: str = Field("", max_length=40)
    commit_web: str = Field("", max_length=40)


class Vincular(DatosEquipo):
    usuario: str
    password: str
    instalacion_id: str


class ErroresIn(BaseModel):
    errores: list[dict] = Field(default_factory=list, max_length=errores.MAX_POR_ENVIO)


class CosidosIn(BaseModel):
    cosidos: list[dict] = Field(default_factory=list, max_length=cosidos.MAX_POR_ENVIO)


def instalacion(authorization: str = Header(""), db: Session = Depends(get_db)) -> Instalacion:
    token = authorization[7:] if authorization.lower().startswith("bearer ") else ""
    fila = auth.instalacion_de_token(db, token)
    if not fila:
        raise HTTPException(status_code=401, detail="Esta instalación tiene que volver a ingresar")
    return fila


def _version_json(fila: Version | None) -> dict | None:
    if not fila:
        return None
    return {
        "id": fila.id,
        "version": fila.version,
        "plataforma": fila.plataforma,
        "archivo": fila.archivo,
        "tamano": fila.tamano,
        "sha256": fila.sha256,
        "notas": fila.notas,
        "publicada": fila.publicada.isoformat(),
        "url": f"/api/v1/versiones/{fila.id}/archivo",
    }


@app.post("/api/v1/vincular")
def api_vincular(datos: Vincular, request: Request, db: Session = Depends(get_db)):
    if not UUID_RE.match(datos.instalacion_id):
        raise HTTPException(status_code=422, detail="Identificador de instalación inválido")
    if datos.plataforma not in versiones.PLATAFORMAS:
        raise HTTPException(status_code=422, detail="Plataforma inválida")
    try:
        usuario = auth.autenticar(db, datos.usuario, datos.password, _ip(request))
    except ErrorUsuario as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    token = auth.vincular(db, usuario, datos.instalacion_id, datos.model_dump(exclude={"usuario", "password", "instalacion_id"}))
    fila = db.get(Instalacion, datos.instalacion_id)
    return {"token": token, "usuario": usuario.username, "nombre": usuario.nombre, **licencias.para_desktop(fila)}


@app.post("/api/v1/estado")
def api_estado(datos: DatosEquipo, fila: Instalacion = Depends(instalacion), db: Session = Depends(get_db)):
    """Cada vez que la desktop busca actualización: deja su versión y recibe la última publicada
    y su licencia."""
    auth.actualizar_instalacion(fila, datos.model_dump())
    db.commit()
    ultima = versiones.ultima(db, fila.plataforma)
    hay_nueva = bool(ultima and versiones.mas_nueva(ultima.version, fila.version))
    return {
        "version_actual": fila.version,
        "hay_nueva": hay_nueva,
        "ultima": _version_json(ultima),
        **licencias.para_desktop(fila),
    }


@app.get("/api/v1/versiones/{version_id}/archivo")
def api_archivo(version_id: int, _fila: Instalacion = Depends(instalacion), db: Session = Depends(get_db)):
    return _archivo(db.get(Version, version_id))


@app.post("/api/v1/errores")
def api_errores(datos: ErroresIn, fila: Instalacion = Depends(instalacion), db: Session = Depends(get_db)):
    fila.ultima_vez = ahora()
    return {"guardados": errores.registrar(db, fila, datos.errores)}


@app.post("/api/v1/cosidos")
def api_cosidos(datos: CosidosIn, fila: Instalacion = Depends(instalacion), db: Session = Depends(get_db)):
    fila.ultima_vez = ahora()
    return {"guardados": cosidos.registrar(db, fila, datos.cosidos)}


@app.exception_handler(HTTPException)
async def _http(request: Request, exc: HTTPException):
    if request.url.path.startswith("/api/") or exc.status_code not in (403, 404):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    return Response(f"{exc.status_code}: {exc.detail}", status_code=exc.status_code, media_type="text/plain; charset=utf-8")
