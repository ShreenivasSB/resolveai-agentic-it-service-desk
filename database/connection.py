"""SQLAlchemy engine and session management for SQLite."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from core.config import get_settings
from database.models import Base

_ENGINE_CACHE: dict[str, Engine] = {}
_SESSION_FACTORY_CACHE: dict[str, sessionmaker[Session]] = {}


def get_engine(db_url: str | None = None) -> Engine:
    """Create or return cached SQLAlchemy engine configured for SQLite concurrency."""
    url = db_url or get_settings().sqlite_url
    if url not in _ENGINE_CACHE:
        engine = create_engine(
            url,
            connect_args={"check_same_thread": False, "timeout": 30},
            future=True,
        )

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.close()

        _ENGINE_CACHE[url] = engine
    return _ENGINE_CACHE[url]


def get_session_factory(db_url: str | None = None) -> sessionmaker[Session]:
    """Return cached sessionmaker bound to the SQLite engine."""
    url = db_url or get_settings().sqlite_url
    if url not in _SESSION_FACTORY_CACHE:
        engine = get_engine(url)
        _SESSION_FACTORY_CACHE[url] = sessionmaker(
            bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
        )
    return _SESSION_FACTORY_CACHE[url]


def init_db(db_url: str | None = None) -> Engine:
    """Create all database tables if they do not exist."""
    engine = get_engine(db_url)
    Base.metadata.create_all(bind=engine)
    # Lightweight forward migration for existing demo SQLite files. New deployments get these
    # columns through metadata creation; SQLite does not support ALTER TABLE ADD COLUMN IF NOT EXISTS.
    inspector = inspect(engine)
    if "approval_requests" in inspector.get_table_names():
        columns = {c["name"] for c in inspector.get_columns("approval_requests")}
        with engine.begin() as conn:
            if "expires_at" not in columns:
                conn.execute(text("ALTER TABLE approval_requests ADD COLUMN expires_at DATETIME"))
            if "execution_claimed_at" not in columns:
                conn.execute(text("ALTER TABLE approval_requests ADD COLUMN execution_claimed_at DATETIME"))
            if "resume_completed_at" not in columns:
                conn.execute(text("ALTER TABLE approval_requests ADD COLUMN resume_completed_at DATETIME"))
            if "governance_recorded_at" not in columns:
                conn.execute(text("ALTER TABLE approval_requests ADD COLUMN governance_recorded_at DATETIME"))
    return engine


@contextmanager
def db_session(db_url: str | None = None) -> Iterator[Session]:
    """Transactional context manager for database sessions."""
    factory = get_session_factory(db_url)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def reset_engine_cache() -> None:
    """Dispose cached engines (used in test isolation)."""
    for engine in _ENGINE_CACHE.values():
        engine.dispose()
    _ENGINE_CACHE.clear()
    _SESSION_FACTORY_CACHE.clear()
