"""
Middleware for error handling, logging, rate limiting, and CORS configuration.

This module provides FastAPI middleware for cross-cutting concerns like
error handling, request logging, rate limiting, and CORS policy enforcement.

Middleware ordering (CRITICAL):
1. RateLimitMiddleware (FIRST - reject before logging/processing)
2. LoggingMiddleware (log after rate limit check)
3. ErrorHandlerMiddleware (handle errors from rate limit + other middleware)
"""

import logging
import time
from datetime import datetime, timedelta

from fastapi import Request, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from src.api.rate_limiter import rate_limiter
from src.service.balancing_service import (
    BalancingServiceError,
    SessionNotFoundError,
)

logger = logging.getLogger(__name__)


class ErrorHandlerMiddleware(BaseHTTPMiddleware):
    """Middleware for handling exceptions and returning standardized error responses."""

    async def dispatch(self, request: Request, call_next):
        """Process request and handle exceptions.

        Args:
            request: Incoming HTTP request
            call_next: Next middleware/route handler

        Returns:
            Response: HTTP response (success or error)
        """
        try:
            response = await call_next(request)
            return response
        except SessionNotFoundError as exc:
            logger.warning(f"Session not found: {exc}")
            return JSONResponse(
                status_code=status.HTTP_404_NOT_FOUND,
                content={
                    "error": "Session not found",
                    "detail": str(exc),
                    "timestamp": datetime.now().isoformat(),
                },
            )
        except BalancingServiceError as exc:
            logger.error(f"Balancing service error: {exc}", exc_info=True)
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={
                    "error": "Balancing service error",
                    "detail": str(exc),
                    "timestamp": datetime.now().isoformat(),
                },
            )
        except Exception as exc:
            logger.error(f"Unhandled exception: {exc}", exc_info=True)
            return JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={
                    "error": "Internal server error",
                    "detail": "An unexpected error occurred. Please try again later.",
                    "timestamp": datetime.now().isoformat(),
                },
            )


class LoggingMiddleware(BaseHTTPMiddleware):
    """Middleware for logging HTTP requests and responses."""

    async def dispatch(self, request: Request, call_next):
        """Log request details and execution time.

        Args:
            request: Incoming HTTP request
            call_next: Next middleware/route handler

        Returns:
            Response: HTTP response
        """
        start_time = time.time()

        # Log request
        logger.info(
            f"Request started: {request.method} {request.url.path}",
            extra={
                "method": request.method,
                "path": request.url.path,
                "client": request.client.host if request.client else "unknown",
            },
        )

        # Process request
        response = await call_next(request)

        # Calculate duration
        duration_ms = (time.time() - start_time) * 1000

        # Log response
        logger.info(
            f"Request completed: {request.method} {request.url.path} - "
            f"Status: {response.status_code} - Duration: {duration_ms:.2f}ms",
            extra={
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )

        # Add custom header with execution time
        response.headers["X-Process-Time"] = f"{duration_ms:.2f}ms"

        return response


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Middleware for rate limiting API requests.

    Uses in-memory rate limiter with sliding window algorithm.
    Client identification: IP address + User-Agent hash (handles shared NAT).

    Rate limits:
    - POST /sessions: 10 requests per hour per client
    - Other endpoints: 100 requests per minute per client
    - Health check: Unlimited (whitelisted)

    For production multi-instance deployment, migrate to Redis-backed limiter.
    """

    # Whitelisted paths (no rate limiting)
    WHITELIST = ["/", "/api/v1/health", "/docs", "/openapi.json", "/redoc"]

    # Whitelisted path prefixes (no rate limiting for Gradio internal API)
    WHITELIST_PREFIXES = ["/gradio_api/", "/assets/", "/file="]

    async def dispatch(self, request: Request, call_next):
        """Check rate limit before processing request.

        Args:
            request: Incoming HTTP request
            call_next: Next middleware/route handler

        Returns:
            Response: HTTP response (or 429 if rate limited)
        """
        # Skip rate limiting for whitelisted paths
        if request.url.path in self.WHITELIST:
            return await call_next(request)

        # Skip rate limiting for whitelisted prefixes (Gradio internal paths)
        if any(request.url.path.startswith(prefix) for prefix in self.WHITELIST_PREFIXES):
            return await call_next(request)

        # Generate client identifier: IP + User-Agent hash
        # This handles shared NAT better than bare IP
        client_ip = request.client.host if request.client else "unknown"
        user_agent = request.headers.get("user-agent", "")
        client_key = f"{client_ip}:{hash(user_agent) % 1000000}"  # Hash to 6 digits

        # Determine rate limit based on endpoint
        if request.method == "POST" and "/sessions" in request.url.path:
            # Session creation: 10 per hour
            limit = 10
            window = timedelta(hours=1)
            limit_type = "session_creation"
            retry_after = 3600
        else:
            # Other API calls: 100 per minute
            limit = 100
            window = timedelta(minutes=1)
            limit_type = "api_request"
            retry_after = 60

        # Check rate limit
        allowed, remaining = rate_limiter.check_limit(
            key=f"{limit_type}:{client_key}",
            limit=limit,
            window=window,
        )

        if not allowed:
            # Rate limit exceeded - return 429
            logger.warning(
                f"Rate limit exceeded for {client_key}: "
                f"{limit_type} limit ({limit} per {window})"
            )
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "error": "Rate limit exceeded",
                    "detail": f"Too many requests. Limit: {limit} per {window}",
                    "retry_after": retry_after,
                    "limit_type": limit_type,
                },
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": "0",
                },
            )

        # Request allowed - process it
        response = await call_next(request)

        # Add rate limit headers to response
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)

        return response
