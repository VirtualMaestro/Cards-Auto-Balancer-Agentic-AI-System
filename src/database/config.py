"""Database configuration and connection management.

This module provides database engine configuration, session management,
and initialization for both SQLite (dev) and PostgreSQL (prod).
"""

import logging
import os
from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import StaticPool

from src import config

logger = logging.getLogger(__name__)


def get_database_url() -> str:
    """Get database URL based on environment.

    Reads DATABASE_TYPE from config or environment variable to determine
    which database to use (SQLite for dev, PostgreSQL for prod).

    Returns:
        SQLAlchemy async database URL

    Raises:
        ValueError: If database type is not supported
    """
    # Allow environment variable to override config
    db_type = os.getenv("DATABASE_TYPE", config.DATABASE_TYPE)

    if db_type == "sqlite":
        # SQLite for development
        db_path = os.getenv("SQLITE_DB_PATH", config.SQLITE_DB_PATH)
        logger.info(f"Using SQLite database: {db_path}")
        return f"sqlite+aiosqlite:///{db_path}"

    elif db_type == "postgresql":
        # PostgreSQL for production
        user = os.getenv("POSTGRES_USER", config.POSTGRES_USER)
        password = os.getenv("POSTGRES_PASSWORD", config.POSTGRES_PASSWORD)
        host = os.getenv("POSTGRES_HOST", config.POSTGRES_HOST)
        port = int(os.getenv("POSTGRES_PORT", str(config.POSTGRES_PORT)))
        database = os.getenv("POSTGRES_DB", config.POSTGRES_DB)

        logger.info(f"Using PostgreSQL database: {host}:{port}/{database}")
        return f"postgresql+asyncpg://{user}:{password}@{host}:{port}/{database}"

    else:
        raise ValueError(f"Unsupported database type: {db_type}")


def create_engine_instance():
    """Create async SQLAlchemy engine.

    Returns:
        Configured async engine for the selected database type
    """
    url = get_database_url()
    db_type = os.getenv("DATABASE_TYPE", config.DATABASE_TYPE)
    debug = os.getenv("DEBUG", str(config.DEBUG)).lower() == "true"

    if db_type == "sqlite":
        # SQLite-specific settings
        return create_async_engine(
            url,
            echo=debug,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    else:
        # PostgreSQL settings
        return create_async_engine(
            url,
            echo=debug,
            pool_size=10,
            max_overflow=20,
        )


# Global engine and session factory
engine = create_engine_instance()
async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """Dependency for FastAPI endpoints.

    Yields:
        Async database session

    Usage:
        @router.get("/example")
        async def example(db: AsyncSession = Depends(get_db_session)):
            # Use db here
            pass
    """
    async with async_session_factory() as session:
        yield session


async def init_database() -> None:
    """Initialize database (create tables).

    Creates all tables defined in models.Base.metadata.
    Safe to call multiple times (won't recreate existing tables).
    """
    from src.database.models import Base

    logger.info("Initializing database...")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database initialized successfully")


async def close_database() -> None:
    """Close database connections.

    Should be called on application shutdown.
    """
    logger.info("Closing database connections...")
    await engine.dispose()
    logger.info("Database connections closed")
