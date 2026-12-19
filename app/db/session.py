from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def get_engine(database_url: str | None = None):
    settings = get_settings()
    url = database_url or settings.database_url
    if not url:
        raise RuntimeError("DATABASE_URL is not configured")
    return create_engine(url, pool_pre_ping=True)


def get_sessionmaker(database_url: str | None = None) -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(database_url), autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()


def get_optional_db() -> Generator[Session | None, None, None]:
    """Yield a DB session when DATABASE_URL is configured, else None.

    This keeps local/tests runnable without a database while allowing the API
    to use DB-backed retrieval when configured.
    """
    settings = get_settings()
    if not settings.database_url:
        yield None
        return
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()
