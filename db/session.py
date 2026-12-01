"""Connexion SQLite, journal d'audit automatique et initialisation du schéma (Alembic)."""

from __future__ import annotations

import contextvars
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event, inspect
from sqlalchemy.orm import Session, sessionmaker

from db.models import AuditLog, Base

APP_DIR = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = APP_DIR / "data" / "fiscalis.db"

current_user: contextvars.ContextVar[str] = contextvars.ContextVar("current_user", default="systeme")


def rules_dir() -> Path:
    """Dossier des référentiels YAML (surchargeable pour les tests et les déploiements)."""
    return Path(os.environ.get("FISCALIS_RULES_DIR", APP_DIR / "rules"))


def database_url() -> str:
    return os.environ.get("FISCALIS_DATABASE_URL", f"sqlite:///{DEFAULT_DB_PATH}")


def make_engine(url: str | None = None) -> Engine:
    url = url or database_url()
    if url.startswith("sqlite:///") and ":memory:" not in url:
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, future=True)
    if url.startswith("sqlite"):

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn: Any, _record: Any) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


@contextmanager
def session_scope(factory: sessionmaker[Session]) -> Iterator[Session]:
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


# --------------------------------------------------------------------------- audit


def _jsonable(value: Any) -> Any:
    if isinstance(value, date | datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    return value


_BULKY = {"extracted_text", "content_before", "content_after"}


def _short(key: str, value: Any) -> Any:
    if key in _BULKY and isinstance(value, str):
        return f"<{len(value)} caractères>"
    return _jsonable(value)


def _snapshot(obj: Any) -> dict[str, Any]:
    state = inspect(obj)
    return {attr.key: _short(attr.key, attr.value) for attr in state.attrs if attr.key in state.mapper.columns}


def _diff(obj: Any) -> dict[str, Any]:
    state = inspect(obj)
    changes: dict[str, Any] = {}
    for attr in state.attrs:
        if attr.key not in state.mapper.columns or attr.key in ("updated_at",):
            continue
        hist = attr.history
        if hist.has_changes():
            before = hist.deleted[0] if hist.deleted else None
            after = hist.added[0] if hist.added else None
            changes[attr.key] = [_short(attr.key, before), _short(attr.key, after)]
    return changes


class ReadOnlyError(Exception):
    """Écriture tentée par un profil en lecture seule."""


@event.listens_for(Session, "before_flush")
def _audit_before_flush(session: Session, _ctx: Any, _instances: Any) -> None:
    if session.info.get("read_only") and (session.new or session.dirty or session.deleted):
        raise ReadOnlyError("Profil en lecture seule : aucune modification n'est autorisée.")
    pending: list[tuple[str, Any, dict[str, Any]]] = session.info.setdefault("_audit_pending", [])
    for obj in session.new:
        if not isinstance(obj, AuditLog):
            pending.append(("create", obj, {}))
    for obj in session.dirty:
        if not isinstance(obj, AuditLog) and session.is_modified(obj, include_collections=False):
            diff = _diff(obj)
            if diff:
                pending.append(("update", obj, diff))
    for obj in session.deleted:
        if not isinstance(obj, AuditLog):
            pending.append(("delete", obj, _snapshot(obj)))


@event.listens_for(Session, "after_flush_postexec")
def _audit_after_flush(session: Session, _ctx: Any) -> None:
    pending = session.info.pop("_audit_pending", [])
    now = datetime.now()
    user = current_user.get()
    for action, obj, changes in pending:
        if action == "create":
            changes = _snapshot(obj)
        session.add(
            AuditLog(
                at=now,
                user=user,
                action=action,
                table_name=obj.__tablename__,
                record_id=str(getattr(obj, "id", None) or getattr(obj, "key", None)),
                changes=changes,
            )
        )


# --------------------------------------------------------------------------- schéma


def upgrade_schema(url: str | None = None) -> None:
    """Applique les migrations Alembic (alembic upgrade head)."""
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(APP_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(APP_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url or database_url())
    command.upgrade(cfg, "head")


FTS_DDL = (
    "CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5("
    "title, body, tokenize = 'unicode61 remove_diacritics 2')"
)


def create_all(engine: Engine) -> None:
    """Création directe du schéma (tests uniquement ; en production, utiliser upgrade_schema)."""
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql(FTS_DDL)
