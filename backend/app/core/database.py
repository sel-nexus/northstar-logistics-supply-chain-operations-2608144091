"""Provide pooled PostgreSQL sessions."""
from collections.abc import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from app.core.config import settings

engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    """Collect the application's mapped tables."""


def get_db() -> Generator[Session, None, None]:
    """Return each request's connection to the pool after use."""
    with SessionLocal() as session:
        yield session
