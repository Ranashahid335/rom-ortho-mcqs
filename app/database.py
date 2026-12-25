"""PostgreSQL / Supabase SQLAlchemy engine and session management.

Strictly rejects SQLite URLs. Designed to work cleanly with both direct
PostgreSQL instances and Supabase connection poolers (PgBouncer).
"""

from __future__ import annotations

import logging
from typing import Generator, Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

logger = logging.getLogger("rom.database")


class Base(DeclarativeBase):
    """Declarative base class for all PostgreSQL ORM models."""


_engine: Optional[Engine] = None
_SessionLocal: Optional[sessionmaker] = None
_last_db_error: Optional[str] = None


def _build_engine() -> Engine:
    settings = get_settings()
    url = settings.normalized_database_url

    connect_args = {
        "connect_timeout": 10,
    }
    # Supabase requires SSL; enforce sslmode=require for supabase hosts if omitted
    lower_url = url.lower()
    if ("supabase.co" in lower_url or "supabase.com" in lower_url) and "sslmode=" not in lower_url:
        connect_args["sslmode"] = "require"

    engine = create_engine(
        url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=10,
        pool_recycle=1800,
        future=True,
        connect_args=connect_args,
    )
    return engine


def init_engine() -> Optional[Engine]:
    """Lazily initialize the PostgreSQL engine and record any config error cleanly."""
    global _engine, _SessionLocal, _last_db_error
    if _engine is not None:
        return _engine
    try:
        engine = _build_engine()
        _engine = engine
        _SessionLocal = sessionmaker(
            bind=_engine,
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
            class_=Session,
        )
        _last_db_error = None
        return _engine
    except Exception as exc:
        _last_db_error = str(exc)
        logger.error("Database engine configuration error: %s", exc)
        return None


def get_engine() -> Engine:
    engine = init_engine()
    if engine is None:
        raise RuntimeError(_last_db_error or "PostgreSQL database is not configured.")
    return engine


def get_session_factory() -> sessionmaker:
    get_engine()
    assert _SessionLocal is not None
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a PostgreSQL session per request."""
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def check_db_health() -> dict:
    """Return PostgreSQL connectivity status without leaking credentials."""
    global _last_db_error
    try:
        engine = init_engine()
        if engine is None:
            return {
                "connected": False,
                "dialect": None,
                "error": _last_db_error or "DATABASE_URL is not configured.",
            }
        with engine.connect() as conn:
            version = conn.execute(text("SELECT version()")).scalar_one_or_none()
        _last_db_error = None
        return {
            "connected": True,
            "dialect": "postgresql",
            "version": (version.split(",")[0] if isinstance(version, str) else "PostgreSQL"),
            "error": None,
        }
    except Exception as exc:
        _last_db_error = str(exc)
        # Never expose passwords if present in exception string
        safe_msg = type(exc).__name__
        if "password authentication failed" in str(exc).lower():
            safe_msg = "Password authentication failed — verify DATABASE_URL credentials."
        elif "could not connect" in str(exc).lower() or "connection refused" in str(exc).lower():
            safe_msg = "Connection refused — verify PostgreSQL/Supabase host and port."
        elif "name or service not known" in str(exc).lower() or "could not translate host" in str(exc).lower():
            safe_msg = "Database host could not be resolved — check DATABASE_URL hostname."
        elif "ssl" in str(exc).lower():
            safe_msg = "SSL connection error — ensure ?sslmode=require for Supabase."
        else:
            safe_msg = str(exc).split("@")[-1][:240]
        return {
            "connected": False,
            "dialect": "postgresql",
            "error": safe_msg,
        }
