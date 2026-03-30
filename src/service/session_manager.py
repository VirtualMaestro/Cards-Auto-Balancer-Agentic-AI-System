"""
Session manager for tracking active balancing sessions.

This module provides in-memory session tracking and lifecycle management for
concurrent balancing sessions. It works alongside the database layer for
persistence while providing fast access to active session metadata.
"""

import asyncio
import uuid
from datetime import datetime
from typing import Any


class SessionManager:
    """Manages active session tracking and lifecycle.

    This class provides in-memory tracking of active balancing sessions with
    thread-safe operations. It's designed to work alongside database persistence,
    providing fast access to session status while the database handles long-term
    storage.

    Attributes:
        _active_sessions: Dictionary mapping session_id to session metadata
        _session_lock: Async lock for thread-safe operations

    Example:
        ```python
        manager = SessionManager()

        # Register new session
        session_id = manager.generate_session_id()
        await manager.register_session(session_id, {
            "user_id": "user_123",
            "status": "running",
            "created_at": datetime.now(),
        })

        # Get session status
        status = await manager.get_session_status(session_id)

        # Clean up after completion
        await manager.cleanup_session(session_id)
        ```
    """

    def __init__(self) -> None:
        """Initialize SessionManager with empty session tracking."""
        self._active_sessions: dict[str, dict[str, Any]] = {}
        self._session_lock = asyncio.Lock()

    @staticmethod
    def generate_session_id() -> str:
        """Generate unique session ID using UUID4.

        Returns:
            UUID string to use as session identifier

        Example:
            ```python
            session_id = SessionManager.generate_session_id()
            # Returns: "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
            ```
        """
        return str(uuid.uuid4())

    async def register_session(
        self,
        session_id: str,
        metadata: dict[str, Any],
    ) -> None:
        """Register a new active session.

        Args:
            session_id: Unique session identifier
            metadata: Session metadata (user_id, status, created_at, etc.)

        Note:
            This is thread-safe and can be called from multiple async contexts.
            Metadata should include at minimum:
            - user_id: str | None
            - status: str ("running" | "paused" | "completed" | "failed")
            - created_at: datetime
        """
        async with self._session_lock:
            self._active_sessions[session_id] = {
                **metadata,
                "registered_at": datetime.now(),
            }

    async def get_session_status(self, session_id: str) -> dict[str, Any]:
        """Get current session status and metadata.

        Args:
            session_id: Session identifier to query

        Returns:
            Session metadata dictionary

        Raises:
            KeyError: If session_id not found in active sessions

        Example:
            ```python
            status = await manager.get_session_status(session_id)
            # Returns: {
            #     "user_id": "user_123",
            #     "status": "running",
            #     "created_at": datetime(...),
            #     "current_iteration": 5,
            #     "max_iterations": 20,
            #     "fitness_score": 0.72,
            # }
            ```
        """
        async with self._session_lock:
            if session_id not in self._active_sessions:
                raise KeyError(f"Session {session_id} not found in active sessions")
            return self._active_sessions[session_id].copy()

    async def update_session_status(
        self,
        session_id: str,
        updates: dict[str, Any],
    ) -> None:
        """Update session metadata.

        Args:
            session_id: Session identifier to update
            updates: Dictionary of fields to update

        Raises:
            KeyError: If session_id not found

        Example:
            ```python
            await manager.update_session_status(session_id, {
                "current_iteration": 10,
                "fitness_score": 0.85,
            })
            ```
        """
        async with self._session_lock:
            if session_id not in self._active_sessions:
                raise KeyError(f"Session {session_id} not found in active sessions")
            self._active_sessions[session_id].update(updates)
            self._active_sessions[session_id]["updated_at"] = datetime.now()

    async def cleanup_session(self, session_id: str) -> None:
        """Remove session from active tracking.

        Args:
            session_id: Session identifier to remove

        Note:
            This only removes from in-memory tracking. Database persistence
            is handled separately by the repository layer.
        """
        async with self._session_lock:
            self._active_sessions.pop(session_id, None)

    async def get_active_sessions(self) -> list[str]:
        """List all active session IDs.

        Returns:
            List of session IDs currently tracked as active

        Example:
            ```python
            active = await manager.get_active_sessions()
            # Returns: ["uuid-1", "uuid-2", "uuid-3"]
            ```
        """
        async with self._session_lock:
            return list(self._active_sessions.keys())

    async def session_exists(self, session_id: str) -> bool:
        """Check if session exists in active tracking.

        Args:
            session_id: Session identifier to check

        Returns:
            True if session is active, False otherwise
        """
        async with self._session_lock:
            return session_id in self._active_sessions

    async def get_session_count(self) -> int:
        """Get count of active sessions.

        Returns:
            Number of currently active sessions

        Example:
            ```python
            count = await manager.get_session_count()
            # Returns: 5
            ```
        """
        async with self._session_lock:
            return len(self._active_sessions)

    async def cleanup_all_sessions(self) -> None:
        """Remove all sessions from active tracking.

        Warning:
            This clears all in-memory session data. Use with caution.
            Typically only used during testing or shutdown.
        """
        async with self._session_lock:
            self._active_sessions.clear()
