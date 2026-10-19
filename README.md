# Portal Papa Field

Servicio liviano para **Papa Field** (la app de escritorio):

- **Descargas:** cada persona con usuario baja el instalador de Windows o Mac.
- **Actualizaciones:** la desktop pregunta "¿hay versión nueva?" y la baja desde acá.
- **Instalaciones:** qué equipos tienen Papa Field, de quién, con qué versión y cuándo se conectaron por última vez.
- **Errores:** las fallas inesperadas que mandan las desktops, agrupadas, para corregirlas. No llegan datos de proyectos. Para cerrar uno: abrirlo (clic en el título), escribir en **Corregido en la versión** la versión que lo arregló y **Marcar como corregido**; si vuelve a pasar en esa versión o una posterior, se reabre solo.
- **Cosidos:** cómo terminó cada cosido de las desktops, no solo si falló: fotos ubicadas, duración, etapas y alertas (pocas fotos ubicadas, muchas devueltas al GPS, escala rara). Un mosaico roto no lanza ninguna excepción y no aparece en Errores; acá sí. Por defecto muestra los que tienen alertas o fallaron; los fallidos traen el final de `surco.log`.
- **Usuarios:** alta, baja y modificación (administración).

No procesa nada pesado: el análisis y el cosido corren en cada computadora. Corre en server1 con Docker, detrás de Cloudflare, en **https://papafield.jugauna.com**.

## Probar en esta computadora

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
set BOOTSTRAP_ADMIN_PASSWORD=una-clave-de-8
.venv\Scripts\python -m uvicorn portal.main:app --port 8100
```

Abrir http://localhost:8100 e ingresar con `admin` y esa clave. Tests: `.venv\Scripts\python -m pytest`.

## Instalar en server1

1. Carpeta de instaladores en el disco compartido (desde Windows queda `P:\portal\versiones`):

   ```
   sudo mkdir -p /mnt/vuelos/portal/versiones
   ```

2. Código y configuración:

   ```
   git clone https://github.com/jugauna/papa-portal.git ~/papa-portal
   cd ~/papa-portal
   cp .env.example .env
   ```

   En `.env`: `AUTH_SECRET` largo y al azar (`openssl rand -hex 32`), `BOOTSTRAP_ADMIN_PASSWORD` para el primer administrador, `CLOUDFLARE_TUNNEL_TOKEN` y `LICENCIA_CLAVE_PRIVADA` (la semilla Ed25519 en hex que firma las licencias; su clave pública está en `papa_field/licencia.py` de Papa Field). Sin esa clave el portal no manda licencias y las desktops conservan la que tienen; si se pierde, hay que generar otra y sacar una versión de Papa Field con la pública nueva.

3. Cloudflare Zero Trust → Networks → Tunnels: crear un túnel **nuevo** `papa-portal` con el hostname `papafield.jugauna.com` → `http://portal:8100`. Es aparte del de papa-analytics: cada compose tiene su red y su `cloudflared`.

4. Levantar:

   ```
   docker compose --profile cloudflare up -d --build
   ```

   La primera vez crea el administrador. Después se puede sacar `BOOTSTRAP_ADMIN_PASSWORD` del `.env`.

**Avisos (opcional):** para enterarte sin entrar al portal, en `.env` poné `AVISOS_TELEGRAM_TOKEN` y `AVISOS_TELEGRAM_CHAT` (un bot de Telegram: lo creás con @BotFather y le escribís una vez para obtener el chat) o `AVISOS_WEBHOOK_URL` (Slack, Discord, ntfy o cualquier servicio que reciba un POST con JSON). Avisa cuando llega un error nuevo o reabierto y cuando un cosido falla o trae alertas, en un solo mensaje por envío. Sin configurar no manda nada, y un aviso que falla no afecta a las desktops.

Actualizar el portal: `git pull && docker compose --profile cloudflare up -d --build`. El esquema de la base se migra solo al arrancar (Alembic).

## Publicar una versión de Papa Field

1. Armar el instalador en la máquina de desarrollo (`instalador\construir.ps1` en Papa Field).
2. Copiarlo a `P:\portal\versiones\`. Va por la red interna: un archivo de varios GB no pasa por Cloudflare, que corta las subidas de más de 100 MB.
3. En el portal, **Versiones**: elegir el archivo, la versión (`0.6.0`), el sistema y las novedades, y **Publicar**.

Las desktops reciben la versión más alta activa de su sistema. **Retirar** deja de ofrecerla (por ejemplo, si salió con un error) y vuelven a recibir la anterior.

## Datos

- `data/portal.db` (SQLite). Copia diaria con la API de backup de SQLite en `/mnt/vuelos/backups/portal-*.db`, se guardan 14.
- Las desktops se identifican con un id propio y un token que reciben al ingresar con usuario y contraseña. Revocar una instalación o desactivar al usuario corta las actualizaciones de ese equipo.
- Los errores traen tipo, mensaje, traza, versión y en qué acción pasó. Las rutas de cada equipo se recortan en la desktop antes de mandarlos.
