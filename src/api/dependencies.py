"""
Dependency injection for FastAPI endpoints.

This module provides dependency injection functions for FastAPI routes,
following best practices for testability and separation of concerns.
"""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession

from src.orchestration.state import BalanceStateDict
from src.database.config import async_session_factory
from src.service.balancing_service import BalancingService
from src.service.session_manager import SessionManager


# Global singletons for API state management
_session_manager: SessionManager | None = None
_balancing_service: BalancingService | None = None
_session_results_cache: dict[str, BalanceStateDict] = {}  # session_id -> results
_db_session_for_service: AsyncSession | None = None  # Day 41: Persistent DB session for service


def get_session_manager() -> SessionManager:
    """Get or create singleton SessionManager instance.

    Returns:
        SessionManager: Global session manager instance

    Note:
        Uses singleton pattern to ensure all endpoints share the same
        session tracking state.
    """
    global _session_manager
    if _session_manager is None:
        _session_manager = SessionManager()
    return _session_manager


def get_results_cache() -> dict[str, BalanceStateDict]:
    """Get global results cache for completed sessions.

    Returns:
        dict: Global cache mapping session_id to BalanceStateDict results

    Note:
        This cache stores completed session results so they can be
        retrieved across different request instances.
    """
    return _session_results_cache


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Get async database session for dependency injection.

    Yields:
        AsyncSession: Database session

    Note:
        Automatically handles session lifecycle (commit/rollback/close).
        Use this for endpoints that need database persistence.
    """
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def init_balancing_service_with_db() -> None:
    """Initialize the singleton BalancingService with database support (Day 41).

    This should be called during application startup (in lifespan context).
    Creates a persistent database session for the service that lives for
    the application lifetime.

    Note:
        Call this from the FastAPI lifespan startup phase.
    """
    global _balancing_service, _db_session_for_service
    if _balancing_service is None:
        # Create persistent database session for service (Day 41)
        # This session lives for the lifetime of the application
        _db_session_for_service = async_session_factory()

        # Initialize with shared SessionManager and results cache
        session_manager = get_session_manager()
        results_cache = get_results_cache()
        _balancing_service = BalancingService(
            session_manager=session_manager,
            results_cache=results_cache,
            db_session=_db_session_for_service  # Day 41: Enable database persistence
        )


async def cleanup_balancing_service() -> None:
    """Cleanup the singleton BalancingService and close database session (Day 41).

    This should be called during application shutdown (in lifespan context).
    """
    global _db_session_for_service
    if _db_session_for_service is not None:
        await _db_session_for_service.close()
        _db_session_for_service = None


def get_balancing_service() -> BalancingService:
    """Get singleton BalancingService instance for dependency injection.

    Returns:
        BalancingService: Singleton service instance

    Note:
        The service must be initialized during startup using
        init_balancing_service_with_db(). If not initialized,
        a service without database persistence will be created.
    """
    global _balancing_service
    if _balancing_service is None:
        # Fallback: Create service without database (shouldn't happen if startup ran correctly)
        session_manager = get_session_manager()
        results_cache = get_results_cache()
        _balancing_service = BalancingService(
            session_manager=session_manager,
            results_cache=results_cache,
            db_session=None  # No database persistence
        )
    return _balancing_service
