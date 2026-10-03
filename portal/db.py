from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from portal.config import settings


class Base(DeclarativeBase):
    pass


def _engine(url: str):
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args)


engine = _engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def usar_base(url: str) -> None:
    """Cambia de base (tests). Las sesiones nuevas usan el engine nuevo."""
    global engine
    settings.database_url = url
    engine = _engine(url)
    SessionLocal.configure(bind=engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


MIGRATIONS = Path(__file__).resolve().parent / "migrations"


def init_db() -> None:
    """El esquema sale solo de las migraciones de Alembic, como en la web."""
    from alembic import command
    from alembic.config import Config

    from portal import models  # noqa: F401
    from portal.auth import bootstrap_admin

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.releases_dir.mkdir(parents=True, exist_ok=True)
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    with engine.begin() as connection:
        cfg.attributes["connection"] = connection
        command.upgrade(cfg, "head")
    db = SessionLocal()
    try:
        usuario = bootstrap_admin(db)
        if usuario:
            print(f"Administrador inicial creado: {usuario.username}", flush=True)
        if settings.auth_secret == "dev-change-me":
            print("AUTH_SECRET usa el valor de desarrollo. Cambialo en .env para internet.", flush=True)
    finally:
        db.close()
