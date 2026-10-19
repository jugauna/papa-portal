from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    data_dir: Path = Path("./data")
    database_url: str = "sqlite:///./data/portal.db"
    # Instaladores. En server1 es /mnt/vuelos/portal/versiones (P:\portal\versiones por Samba):
    # se copian ahí y se publican desde Administración → Versiones, sin pasar por Cloudflare.
    releases_dir: Path = Path("./data/versiones")
    backup_dir: Path = Path("./data/backups")
    backup_keep: int = 14
    backup_every_hours: int = 24

    auth_secret: str = "dev-change-me"
    bootstrap_admin_user: str = "admin"
    bootstrap_admin_password: str = ""
    cookie_secure: bool = False
    session_days: int = 14

    # Una instalación que no aparece hace más de estos días se marca "sin conexión".
    dias_sin_conexion: int = 30

    # Firma las licencias de la desktop (portal/licencias.py): Ed25519, 32 bytes en hex.
    # Sin clave, el portal no manda licencias y las desktops se quedan con la que tienen.
    licencia_clave_privada: str = ""

    # Avisos al administrador (portal/avisos.py). Opcionales: sin configurar no se manda nada.
    avisos_telegram_token: str = ""
    avisos_telegram_chat: str = ""
    avisos_webhook_url: str = ""


settings = Settings()
