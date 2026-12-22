"""Database session management (SQLAlchemy 2.0 async)."""
from __future__ import annotations

import logging
from collections.abc import AsyncGenerator

from sqlalchemy import inspect
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import is_local_env, settings

log = logging.getLogger("db")


class Base(DeclarativeBase):
    pass


def db_connect_args(url: str) -> dict:
    """Require SSL for remote Postgres; local and docker-compose hosts usually have none (F20)."""
    u = make_url(url)
    if not u.drivername.startswith("postgresql") or "sslmode" in u.query or "ssl" in u.query:
        return {}
    host = u.host or "localhost"
    is_local = host in ("localhost", "127.0.0.1", "::1") or host.startswith("/") or "." not in host
    if is_local:
        return {}
    return {"ssl": "require"} if "asyncpg" in u.drivername else {"sslmode": "require"}


_engine_kwargs: dict = {"echo": settings.DEBUG, "pool_pre_ping": True}
if settings.DATABASE_URL.startswith("postgresql"):
    _engine_kwargs |= {
        "connect_args": db_connect_args(settings.DATABASE_URL),
        "pool_size": settings.DB_POOL_SIZE,
        "max_overflow": settings.DB_MAX_OVERFLOW,
        "pool_recycle": 300,
    }

if settings.ENVIRONMENT == "test":  # tests use several event loops; pooled connections cannot be shared between them
    for k in ("pool_size", "max_overflow", "pool_recycle"):
        _engine_kwargs.pop(k, None)
    _engine_kwargs["poolclass"] = NullPool

engine = create_async_engine(settings.DATABASE_URL, **_engine_kwargs)
SessionLocal = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
async_session_maker = SessionLocal


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session

get_session = get_db


def _missing_columns(conn) -> list[str]:
    insp = inspect(conn)
    missing = []
    for table in Base.metadata.sorted_tables:
        if not insp.has_table(table.name):
            missing.append(table.name)
            continue
        have = {c["name"] for c in insp.get_columns(table.name)}
        missing += [f"{table.name}.{c.name}" for c in table.columns if c.name not in have]
    return missing


async def init_db() -> None:
    """Local development creates tables directly; everywhere else Alembic owns the schema (F19).

    Either way, stop with a clear message when the schema is behind the code, instead of
    failing later with a 500 on some route.
    """
    from app import models  # noqa: F401  (register models on Base.metadata)

    async with engine.begin() as conn:
        if is_local_env(settings):
            await conn.run_sync(Base.metadata.create_all)
        missing = await conn.run_sync(_missing_columns)
    if missing:
        raise RuntimeError(
            "Database schema is out of date (missing: " + ", ".join(missing[:8])
            + "). Run: alembic upgrade head"
        )
