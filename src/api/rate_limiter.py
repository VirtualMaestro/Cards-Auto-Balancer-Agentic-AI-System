"""
In-memory rate limiter with sliding window algorithm.

This module provides a simple, single-instance rate limiter suitable for
development and small-scale deployments. For production multi-instance
deployments, consider Redis-backed rate limiting (e.g., slowapi with Redis).

Key design decisions:
- Sliding window algorithm (accurate, minimal memory)
- In-memory storage (no external dependencies)
- Thread-safe using dict operations (GIL protection)
- Automatic cleanup of old timestamps

Limitations:
- Only works for single-instance deployments
- Rate limits reset on server restart
- No distributed coordination across instances

For multi-instance production, migrate to Redis-backed solution:
```python
from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(
    key_func=get_remote_address,
    storage_uri="redis://localhost:6379"
)
```
"""

import logging
from collections import defaultdict
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


class InMemoryRateLimiter:
    """Simple in-memory rate limiter using sliding window algorithm.

    This limiter tracks request timestamps per key and allows requests
    only if they fall within the rate limit for the time window.

    Thread-safe for single-process deployments (protected by Python GIL).

    Example:
        >>> limiter = InMemoryRateLimiter()
        >>> allowed, remaining = limiter.check_limit(
        ...     key="user_123",
        ...     limit=10,
        ...     window=timedelta(hours=1)
        ... )
        >>> if allowed:
        ...     # Process request
        ...     print(f"Remaining: {remaining}")
        ... else:
        ...     # Reject request with 429
        ...     print("Rate limit exceeded")
    """

    def __init__(self):
        """Initialize rate limiter with empty request tracking."""
        # key -> list of request timestamps
        self._requests: dict[str, list[datetime]] = defaultdict(list)
        logger.info("Initialized InMemoryRateLimiter (single-instance mode)")

    def check_limit(
        self,
        key: str,
        limit: int,
        window: timedelta,
    ) -> tuple[bool, int]:
        """Check if request is allowed under rate limit.

        This method:
        1. Cleans up old timestamps outside the window
        2. Counts requests within the window
        3. Allows request if under limit
        4. Records timestamp if allowed

        Args:
            key: Unique identifier for rate limit (e.g., "user_123", "ip_192.168.1.1")
            limit: Maximum number of requests allowed in window
            window: Time window for rate limit (e.g., timedelta(hours=1))

        Returns:
            Tuple of (allowed: bool, remaining: int)
            - allowed: True if request is allowed, False if rate limit exceeded
            - remaining: Number of remaining requests in window (0 if exceeded)

        Example:
            >>> # Allow 10 requests per hour
            >>> allowed, remaining = limiter.check_limit(
            ...     key="user_abc",
            ...     limit=10,
            ...     window=timedelta(hours=1)
            ... )
            >>> if allowed:
            ...     print(f"Request allowed, {remaining} remaining")
            ... else:
            ...     print("Rate limit exceeded, retry later")
        """
        now = datetime.now()
        cutoff = now - window

        # Clean up old timestamps (outside the sliding window)
        self._requests[key] = [
            ts for ts in self._requests[key] if ts > cutoff
        ]

        # Count requests in current window
        count = len(self._requests[key])

        # Check if over limit
        if count >= limit:
            logger.warning(
                f"Rate limit exceeded for key '{key}': "
                f"{count}/{limit} requests in {window}"
            )
            return False, 0

        # Allow request and record timestamp
        self._requests[key].append(now)
        remaining = limit - count - 1

        logger.debug(
            f"Rate limit check passed for key '{key}': "
            f"{count + 1}/{limit} requests, {remaining} remaining"
        )

        return True, remaining

    def reset(self, key: str) -> None:
        """Reset rate limit for a specific key.

        Useful for testing or manual override.

        Args:
            key: Rate limit key to reset

        Example:
            >>> limiter.reset("user_123")  # Clear all requests for user
        """
        if key in self._requests:
            del self._requests[key]
            logger.info(f"Reset rate limit for key '{key}'")

    def reset_all(self) -> None:
        """Reset all rate limits.

        Useful for testing or server maintenance.
        """
        self._requests.clear()
        logger.info("Reset all rate limits")

    def get_request_count(self, key: str, window: timedelta) -> int:
        """Get current request count for a key within a window.

        Args:
            key: Rate limit key
            window: Time window to check

        Returns:
            Number of requests within the window

        Example:
            >>> count = limiter.get_request_count("user_123", timedelta(hours=1))
            >>> print(f"User has made {count} requests in the last hour")
        """
        now = datetime.now()
        cutoff = now - window

        # Clean up old timestamps
        self._requests[key] = [
            ts for ts in self._requests[key] if ts > cutoff
        ]

        return len(self._requests[key])

    def __repr__(self) -> str:
        total_keys = len(self._requests)
        total_requests = sum(len(timestamps) for timestamps in self._requests.values())
        return (
            f"InMemoryRateLimiter("
            f"tracked_keys={total_keys}, "
            f"active_requests={total_requests})"
        )


# Global rate limiter instance
# Shared across all API requests in this process
rate_limiter = InMemoryRateLimiter()
