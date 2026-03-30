"""
FastAPI application for Card Battle Auto-Balancer REST API.

This module sets up the FastAPI application with middleware, routes,
and lifecycle management.
"""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.api.middleware import ErrorHandlerMiddleware, LoggingMiddleware, RateLimitMiddleware
from src.api.routes import router

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


# ============================================================================
# Lifespan Context Manager
# ============================================================================


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan context manager for startup and shutdown logic.

    This replaces the deprecated @app.on_event decorators with the modern
    lifespan pattern recommended by FastAPI.

    Startup phase:
        - Initialize database (Day 41 - SQLite persistence)
        - Initialize app state for background task registry
        - Log API startup information

    Shutdown phase:
        - Cancel all active background balancing tasks
        - Close database connections
        - Wait for graceful shutdown with timeout
    """
    # ===== STARTUP =====
    logger.info("Starting Card Battle Auto-Balancer API...")

    # Initialize database (Day 41 - SQLite persistence)
    try:
        from src.database.config import init_database
        await init_database()
        logger.info("Database initialized successfully")
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")
        logger.warning("API will run without database persistence (pause/resume disabled)")

    # Initialize BalancingService with database support (Day 41)
    try:
        from src.api.dependencies import init_balancing_service_with_db
        await init_balancing_service_with_db()
        logger.info("BalancingService initialized with database persistence")
    except Exception as e:
        logger.error(f"Failed to initialize BalancingService with database: {e}")
        logger.warning("BalancingService will run without database persistence (pause/resume disabled)")

    # Initialize app state for background task registry
    # This allows proper lifecycle management of long-running balancing tasks
    app.state.active_tasks = {}  # session_id -> asyncio.Task
    logger.info("Initialized task registry in app state")

    logger.info("API version: 1.0.0")
    logger.info("OpenAPI docs available at: http://localhost:8000/docs")
    logger.info("API ready to accept requests")

    yield  # Application runs here

    # ===== SHUTDOWN =====
    logger.info("Shutting down Card Battle Auto-Balancer API...")

    # Cancel all active background tasks
    if hasattr(app.state, 'active_tasks') and app.state.active_tasks:
        logger.info(f"Cancelling {len(app.state.active_tasks)} active balancing tasks...")

        for session_id, task in app.state.active_tasks.items():
            if not task.done():
                logger.info(f"Cancelling task for session {session_id}")
                task.cancel()

        # Wait for all tasks to complete cancellation (with timeout)
        pending_tasks = [t for t in app.state.active_tasks.values() if not t.done()]
        if pending_tasks:
            try:
                await asyncio.wait_for(
                    asyncio.gather(*pending_tasks, return_exceptions=True),
                    timeout=10.0
                )
                logger.info("All background tasks cancelled successfully")
            except asyncio.TimeoutError:
                logger.warning("Timeout waiting for background tasks to cancel")
    else:
        logger.info("No active tasks to cancel")

    # Cleanup BalancingService and close its database session (Day 41)
    try:
        from src.api.dependencies import cleanup_balancing_service
        await cleanup_balancing_service()
        logger.info("BalancingService cleanup complete")
    except Exception as e:
        logger.error(f"Error cleaning up BalancingService: {e}")

    # Close database connections (Day 41)
    try:
        from src.database.config import close_database
        await close_database()
        logger.info("Database connections closed")
    except Exception as e:
        logger.error(f"Error closing database: {e}")

    logger.info("API shutdown complete")


# Create FastAPI application with lifespan
app = FastAPI(
    title="Card Battle Auto-Balancer API",
    description=(
        "REST API for intelligent card game balancing using multi-agent LLM orchestration. "
        "Automatically balances card parameters to achieve target gameplay metrics "
        "through iterative reasoning and simulation."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)


# ============================================================================
# CORS Configuration
# ============================================================================

# CORS origins for frontend access
CORS_ORIGINS = [
    "http://localhost:3000",  # Next.js default
    "http://localhost:7860",  # Gradio UI
    "http://127.0.0.1:3000",
    "http://127.0.0.1:7860",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================================
# Custom Middleware
# ============================================================================
#
# CRITICAL: Middleware execution order in FastAPI/Starlette
# - Middleware is executed in REVERSE order of registration
# - Last added middleware = First to execute (outermost layer)
#
# Desired execution order:
# 1. RateLimitMiddleware (reject early, before logging)
# 2. LoggingMiddleware (log after rate check)
# 3. ErrorHandlerMiddleware (catch errors from rate limit + other middleware)
#
# Therefore, register in REVERSE order:

# Add error handling middleware (innermost - runs 3rd)
app.add_middleware(ErrorHandlerMiddleware)

# Add logging middleware (middle - runs 2nd)
app.add_middleware(LoggingMiddleware)

# Add rate limiting middleware (outermost - runs 1st)
app.add_middleware(RateLimitMiddleware)


# ============================================================================
# Routes
# ============================================================================

# Include API routes
app.include_router(router)


# ============================================================================
# API Info Endpoint
# ============================================================================


@app.get("/api/info", tags=["root"])
async def api_info():
    """API information endpoint (moved from root to preserve Gradio at /).

    Returns:
        dict: API information and available endpoints
    """
    return {
        "name": "Card Battle Auto-Balancer API",
        "version": "1.0.0",
        "description": "REST API for intelligent card game balancing",
        "docs": "/docs",
        "health": "/api/v1/health",
        "endpoints": {
            "create_session": "POST /api/v1/sessions",
            "get_status": "GET /api/v1/sessions/{id}",
            "get_results": "GET /api/v1/sessions/{id}/results",
            "export_csv": "GET /api/v1/sessions/{id}/export",
        },
    }


# ============================================================================
# Root Endpoint
# ============================================================================


@app.get("/", tags=["root"])
async def root():
    """Root endpoint with API information.

    Returns:
        dict: Welcome message and links to API resources
    """
    return {
        "message": "Card Battle Auto-Balancer API",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/api/v1/health",
        "note": "Gradio UI deployed separately. Check deployment docs for UI URL.",
    }


# ============================================================================
# Development Server
# ============================================================================

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "src.api.main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        log_level="info",
    )
