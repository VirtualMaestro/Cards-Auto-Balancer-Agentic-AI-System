"""
WebSocket broadcast system for session events.

This module provides a simple, in-memory broadcast mechanism for streaming
session updates to multiple WebSocket clients using asyncio.Queue.

Key design decisions:
- One SessionBroadcaster per session
- One asyncio.Queue per WebSocket client (isolated backpressure)
- Event buffering (50 events) for late-arriving clients (solves race conditions)
- Thread-safe with asyncio.Lock for concurrent access
- Non-blocking broadcast (drops events if client queue full)
- Automatic cleanup when all clients disconnect
"""

import asyncio
import logging
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)


class SessionBroadcaster:
    """Manages WebSocket broadcast for a single balancing session.

    Uses asyncio.Queue to distribute events to multiple WebSocket clients.
    Each client gets its own queue to handle backpressure independently.

    Example:
        >>> broadcaster = SessionBroadcaster("session-123")
        >>> client_queue = broadcaster.add_listener("client-1")
        >>> await broadcaster.broadcast({"type": "iteration_update", ...})
        >>> event = await client_queue.get()
    """

    def __init__(self, session_id: str, max_queue_size: int = 100):
        """Initialize broadcaster for a session.

        Args:
            session_id: Session identifier
            max_queue_size: Maximum events per client queue (backpressure limit)
        """
        self.session_id = session_id
        self.max_queue_size = max_queue_size
        self.listeners: dict[str, asyncio.Queue[dict[str, Any]]] = {}
        self.event_buffer: list[dict[str, Any]] = []  # Buffer recent events for late-arriving clients
        self.max_buffer_size = 50  # Keep last 50 events (increased from 10)
        self._lock = asyncio.Lock()  # Thread safety for concurrent access
        logger.info(f"Created broadcaster for session {session_id}")

    async def add_listener(self, client_id: str) -> asyncio.Queue[dict[str, Any]]:
        """Register a new WebSocket client listener and backfill buffered events.

        This method is async to ensure thread-safe backfilling with broadcast().

        Args:
            client_id: Unique client identifier

        Returns:
            Queue for this client to receive events

        Example:
            >>> queue = await broadcaster.add_listener("client-abc")
            >>> event = await queue.get()
        """
        if client_id in self.listeners:
            logger.warning(
                f"Client {client_id} already registered for session {self.session_id}"
            )
            return self.listeners[client_id]

        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(
            maxsize=self.max_queue_size
        )

        # CRITICAL: Acquire lock to prevent race with broadcast()
        # This ensures backfilling and listener registration happen atomically
        async with self._lock:
            # Backfill buffered events to new listener (solves late arrival problem)
            for event in self.event_buffer:
                try:
                    queue.put_nowait(event)
                except asyncio.QueueFull:
                    logger.warning(
                        f"Client {client_id} queue full during backfill, "
                        f"skipping buffered events"
                    )
                    break

            # Add listener to dict while still holding lock
            self.listeners[client_id] = queue

        logger.info(
            f"Added listener {client_id} to session {self.session_id}, "
            f"sent {len(self.event_buffer)} buffered events "
            f"(total listeners: {len(self.listeners)})"
        )
        return queue

    def remove_listener(self, client_id: str) -> None:
        """Unregister a WebSocket client listener.

        Args:
            client_id: Client identifier to remove
        """
        if client_id in self.listeners:
            self.listeners.pop(client_id)
            logger.info(
                f"Removed listener {client_id} from session {self.session_id} "
                f"(remaining listeners: {len(self.listeners)})"
            )

    async def broadcast(self, event: dict[str, Any]) -> None:
        """Broadcast event to all connected clients and buffer for future listeners.

        Events are buffered to support late-arriving clients (solves race conditions).
        If a client's queue is full, the event is dropped for that client only.
        This ensures slow clients don't block the balancing process.

        Args:
            event: Event data to broadcast (must be JSON-serializable)

        Example:
            >>> await broadcaster.broadcast({
            ...     "type": "iteration_update",
            ...     "iteration": 5,
            ...     "fitness_score": 0.85,
            ... })
        """
        async with self._lock:
            # Add timestamp to all events
            event_with_timestamp = {
                **event,
                "timestamp": datetime.now().isoformat(),
                "session_id": self.session_id,
            }

            # Add to buffer first (for late-arriving clients)
            self.event_buffer.append(event_with_timestamp)
            if len(self.event_buffer) > self.max_buffer_size:
                self.event_buffer.pop(0)  # Remove oldest event

            # Skip broadcast if no listeners (events are buffered for future clients)
            if not self.listeners:
                return

            # Broadcast to all current listeners (non-blocking)
            dropped_count = 0
            for client_id, queue in list(self.listeners.items()):
                try:
                    queue.put_nowait(event_with_timestamp)
                except asyncio.QueueFull:
                    dropped_count += 1
                    logger.warning(
                        f"Client {client_id} queue full (size={self.max_queue_size}), "
                        f"dropping event type={event.get('type')}"
                    )

            if dropped_count > 0:
                logger.warning(
                    f"Dropped event for {dropped_count}/{len(self.listeners)} clients "
                    f"in session {self.session_id}"
                )

    @property
    def has_listeners(self) -> bool:
        """Check if any clients are listening."""
        return len(self.listeners) > 0

    def __repr__(self) -> str:
        return (
            f"SessionBroadcaster(session_id={self.session_id}, "
            f"listeners={len(self.listeners)})"
        )


# Global registry: session_id -> SessionBroadcaster
# This is cleaned up when all clients disconnect from a session
broadcasters: dict[str, SessionBroadcaster] = {}


def get_or_create_broadcaster(session_id: str) -> SessionBroadcaster:
    """Get existing broadcaster or create new one for session.

    Args:
        session_id: Session identifier

    Returns:
        SessionBroadcaster instance
    """
    if session_id not in broadcasters:
        broadcasters[session_id] = SessionBroadcaster(session_id)
    return broadcasters[session_id]


def cleanup_broadcaster(session_id: str) -> None:
    """Remove broadcaster if no listeners remain.

    Args:
        session_id: Session identifier
    """
    if session_id in broadcasters:
        broadcaster = broadcasters[session_id]
        if not broadcaster.has_listeners:
            broadcasters.pop(session_id)
            logger.info(f"Cleaned up broadcaster for session {session_id}")
