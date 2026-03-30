"""
API route handlers for balancing sessions.

This module implements the REST API endpoints for creating, monitoring,
and retrieving balancing sessions.
"""

import asyncio
import logging
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect, status
from fastapi.responses import FileResponse

from src.api.broadcast import broadcasters, get_or_create_broadcaster, cleanup_broadcaster
from src.api.converters import SchemaConverter
from src.api.dependencies import get_balancing_service, get_session_manager
from src.api.schemas import (
    BalanceResultResponse,
    CreateSessionRequest,
    HealthCheckResponse,
    PauseSessionResponse,
    ResumeSessionResponse,
    SessionResponse,
    SessionStatusResponse,
)
from src.service.balancing_service import BalancingService
from src.service.session_manager import SessionManager

# Import plugins package to trigger auto-registration
import src.plugins  # noqa: F401

logger = logging.getLogger(__name__)

# Create API router
router = APIRouter(prefix="/api/v1", tags=["balancing"])


# ============================================================================
# Helper Functions
# ============================================================================


async def run_balancing_background(
    session_id: str,
    service: BalancingService,
    session_manager: SessionManager,
) -> None:
    """Run balancing in background and update session status.

    Args:
        session_id: Session identifier
        service: Balancing service instance
        session_manager: Session manager for status updates

    Note:
        This function runs as a background task and updates the session
        status as iterations complete.
    """
    try:
        logger.info(f"Starting background balancing for session {session_id}")

        # Update status to running
        await session_manager.update_session_status(
            session_id,
            {
                "status": "running",
                "updated_at": datetime.now(),
            },
        )

        # Get broadcaster (should always exist since we create it on POST /sessions)
        # Late-arriving WebSocket clients will add themselves as listeners
        broadcaster = broadcasters.get(session_id)
        if broadcaster:
            logger.info(
                f"Broadcasting enabled for session {session_id} "
                f"({len(broadcaster.listeners)} active listeners)"
            )
        else:
            # This shouldn't happen anymore, but keep the guard for safety
            logger.warning(f"No broadcaster found for session {session_id} (this is unexpected)")

        # Run balancing and stream updates
        iteration_count = 0
        async for state in service.stream_updates(session_id, broadcaster=broadcaster):
            iteration_count += 1
            # Update session with current progress
            await session_manager.update_session_status(
                session_id,
                {
                    "current_iteration": state.get("iteration", 0),
                    "current_fitness": state.get("fitness_score"),
                    "updated_at": datetime.now(),
                },
            )

        # Mark as completed
        await session_manager.update_session_status(
            session_id,
            {
                "status": "completed",
                "updated_at": datetime.now(),
                "completion_time": datetime.now(),
            },
        )

        logger.info(
            f"Background balancing completed for session {session_id} "
            f"({iteration_count} iterations)"
        )

    except Exception as e:
        logger.error(f"Background balancing failed for session {session_id}: {e}", exc_info=True)
        # Mark as failed
        await session_manager.update_session_status(
            session_id,
            {
                "status": "failed",
                "error": str(e),
                "updated_at": datetime.now(),
                "completion_time": datetime.now(),
            },
        )
    finally:
        # CRITICAL FIX: Clean up broadcaster if no clients ever connected
        # Prevents memory leak when sessions complete without WebSocket listeners
        broadcaster = broadcasters.get(session_id)
        if broadcaster and not broadcaster.has_listeners:
            cleanup_broadcaster(session_id)
            logger.info(
                f"Cleaned up unused broadcaster for session {session_id} "
                f"(no WebSocket clients connected)"
            )


# ============================================================================
# API Endpoints
# ============================================================================


@router.get("/health", response_model=HealthCheckResponse, summary="Health check endpoint")
async def health_check(
    session_manager: SessionManager = Depends(get_session_manager),
) -> HealthCheckResponse:
    """Check API health status.

    Returns:
        HealthCheckResponse: Health status with active session count

    Example:
        ```
        GET /api/v1/health
        ```
    """
    active_sessions = await session_manager.get_session_count()

    return HealthCheckResponse(
        status="healthy",
        timestamp=datetime.now(),
        active_sessions=active_sessions,
        version="1.0.0",
    )


@router.get("/games", summary="List available games")
async def list_games() -> list[dict[str, str]]:
    """List all available game plugins.

    Returns:
        List of available games with game_id and game_name

    Example:
        ```
        GET /api/v1/games
        ```

    Response:
        ```json
        [
            {"game_id": "hearthstone", "game_name": "Hearthstone"}
        ]
        ```
    """
    from src.plugins.registry import PluginRegistry

    return PluginRegistry.list_games()


@router.post(
    "/sessions",
    response_model=SessionResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Create new balancing session",
)
async def create_session(
    request: CreateSessionRequest,
    req: Request,
    service: BalancingService = Depends(get_balancing_service),
    session_manager: SessionManager = Depends(get_session_manager),
) -> SessionResponse:
    """Create a new card balancing session.

    Args:
        request: Session creation request with cards and configuration

    Returns:
        SessionResponse: Session details with session_id

    Raises:
        HTTPException: If validation fails or service error occurs

    Example:
        ```
        POST /api/v1/sessions
        {
            "cards": [...],
            "max_iterations": 20
        }
        ```

    Note:
        Balancing runs in the background. Use GET /sessions/{id} to check progress.
    """
    try:
        # Convert API schemas to domain models
        cards = SchemaConverter.cards_schema_to_cards(request.cards)
        game_config = SchemaConverter.game_config_schema_to_game_config(request.game_config)
        balance_goals = SchemaConverter.balance_goals_schema_to_balance_goals(
            request.balance_goals
        )

        # Start session (creates session but doesn't run balancing yet)
        session_id = await service.start_session(
            cards=cards,
            game_config=game_config,
            balance_goals=balance_goals,
            max_iterations=request.max_iterations,
            user_id=request.user_id,
            game_name=request.game_name,  # Pass game_name to service
        )

        # Register session in session manager
        await session_manager.register_session(
            session_id,
            {
                "status": "pending",
                "current_iteration": 0,
                "max_iterations": request.max_iterations,
                "current_fitness": None,
                "created_at": datetime.now(),
                "updated_at": datetime.now(),
                "completion_time": None,
                "user_id": request.user_id,
                "game_name": request.game_name,  # Store game_name in metadata
            },
        )

        # CRITICAL FIX: Create broadcaster immediately (even with 0 listeners)
        # This ensures late-arriving WebSocket clients can receive events
        get_or_create_broadcaster(session_id)
        logger.info(f"Created broadcaster for session {session_id} (0 listeners initially)")

        # Start background balancing task using asyncio.create_task
        # Store in app state for proper lifecycle management (not global dict)
        # This allows tasks to outlive individual requests (POST -> WebSocket -> GET status)
        task = asyncio.create_task(
            run_balancing_background(session_id, service, session_manager)
        )

        # Ensure active_tasks exists (defensive for TestClient where startup may not run)
        if not hasattr(req.app.state, 'active_tasks'):
            req.app.state.active_tasks = {}

        req.app.state.active_tasks[session_id] = task

        logger.info(f"Created session {session_id} with {len(cards)} cards, task stored in app state")

        return SessionResponse(
            session_id=session_id,
            status="pending",
            created_at=datetime.now(),
            message="Balancing session created successfully. Use GET /sessions/{id} to check progress.",
        )

    except HTTPException:
        # Re-raise HTTP exceptions (from converters)
        raise
    except Exception as e:
        logger.error(f"Failed to create session: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create session: {str(e)}",
        )


@router.get(
    "/sessions/{session_id}",
    response_model=SessionStatusResponse,
    summary="Get session status",
)
async def get_session_status(
    session_id: str,
    session_manager: SessionManager = Depends(get_session_manager),
) -> SessionStatusResponse:
    """Get current status of a balancing session.

    Args:
        session_id: Session identifier

    Returns:
        SessionStatusResponse: Current session status and progress

    Raises:
        HTTPException: If session not found (404)

    Example:
        ```
        GET /api/v1/sessions/550e8400-e29b-41d4-a716-446655440000
        ```
    """
    try:
        session_data = await session_manager.get_session_status(session_id)

        return SessionStatusResponse(
            session_id=session_id,
            status=session_data["status"],
            current_iteration=session_data["current_iteration"],
            max_iterations=session_data["max_iterations"],
            current_fitness=session_data.get("current_fitness"),
            created_at=session_data["created_at"],
            updated_at=session_data["updated_at"],
            completion_time=session_data.get("completion_time"),
            game_name=session_data.get("game_name", "hearthstone"),  # Include game_name
        )

    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found",
        )


@router.get(
    "/sessions/{session_id}/results",
    response_model=BalanceResultResponse,
    summary="Get balancing results",
)
async def get_session_results(
    session_id: str,
    service: BalancingService = Depends(get_balancing_service),
    session_manager: SessionManager = Depends(get_session_manager),
) -> BalanceResultResponse:
    """Get final balancing results for a completed session.

    Args:
        session_id: Session identifier

    Returns:
        BalanceResultResponse: Final balanced cards and metrics

    Raises:
        HTTPException: If session not found (404) or not completed (400)

    Example:
        ```
        GET /api/v1/sessions/550e8400-e29b-41d4-a716-446655440000/results
        ```
    """
    try:
        # Check session status
        session_data = await session_manager.get_session_status(session_id)

        if session_data["status"] != "completed":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Session not completed yet (current status: {session_data['status']})",
            )

        # Get results from service
        results = await service.get_results(session_id)

        # Extract data
        balanced_cards = results["current_cards"]
        initial_fitness = results.get("baseline_fitness", 0.0)
        final_fitness = results.get("fitness_score", 0.0)
        total_iterations = results.get("iteration", 0)

        # Calculate improvement
        improvement = 0.0
        if initial_fitness > 0:
            improvement = ((final_fitness - initial_fitness) / initial_fitness) * 100

        # Convert cards to schemas
        balanced_cards_schema = SchemaConverter.cards_to_cards_schema(balanced_cards)

        # Generate reasoning summary
        reasoning_summary = f"Balancing completed in {total_iterations} iterations. "
        reasoning_summary += f"Fitness improved from {initial_fitness:.3f} to {final_fitness:.3f}."

        return BalanceResultResponse(
            session_id=session_id,
            status="completed",
            balanced_cards=balanced_cards_schema,
            initial_fitness=initial_fitness,
            final_fitness=final_fitness,
            total_iterations=total_iterations,
            improvement=improvement,
            reasoning_summary=reasoning_summary,
        )

    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found",
        )
    except HTTPException:
        # Re-raise HTTP exceptions
        raise
    except Exception as e:
        logger.error(f"Failed to get results for session {session_id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to get results: {str(e)}",
        )


@router.get(
    "/sessions/{session_id}/export",
    response_class=FileResponse,
    summary="Export balanced cards as CSV",
)
async def export_session_csv(
    session_id: str,
    service: BalancingService = Depends(get_balancing_service),
    session_manager: SessionManager = Depends(get_session_manager),
) -> FileResponse:
    """Export balanced cards as CSV file.

    Args:
        session_id: Session identifier

    Returns:
        FileResponse: CSV file download

    Raises:
        HTTPException: If session not found (404) or not completed (400)

    Example:
        ```
        GET /api/v1/sessions/550e8400-e29b-41d4-a716-446655440000/export
        ```
    """
    try:
        # Check session status
        session_data = await session_manager.get_session_status(session_id)

        if session_data["status"] != "completed":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Session not completed yet (current status: {session_data['status']})",
            )

        # Export CSV
        csv_path = await service.export_csv(session_id)

        # Verify file exists
        if not Path(csv_path).exists():
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="CSV export failed",
            )

        # Return file download
        return FileResponse(
            path=csv_path,
            media_type="text/csv",
            filename=f"balanced_cards_{session_id}.csv",
        )

    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Session '{session_id}' not found",
        )
    except HTTPException:
        # Re-raise HTTP exceptions
        raise
    except Exception as e:
        logger.error(f"Failed to export CSV for session {session_id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to export CSV: {str(e)}",
        )


# ============================================================================
# WebSocket Streaming
# ============================================================================


@router.websocket("/ws/sessions/{session_id}")
async def websocket_session_stream(
    websocket: WebSocket,
    session_id: str,
    session_manager: SessionManager = Depends(get_session_manager),
):
    """Stream real-time iteration updates via WebSocket.

    This endpoint allows WebSocket clients to receive live updates as a balancing
    session progresses. Events are broadcast to all connected clients for the session.

    Events sent:
    - `iteration_update`: After each iteration completes
      ```json
      {
        "type": "iteration_update",
        "iteration": 5,
        "fitness_score": 0.85,
        "converged": false,
        "current_metrics": {...},
        "timestamp": "2025-11-18T10:30:45.123Z",
        "session_id": "abc123"
      }
      ```

    - `session_complete`: When balancing finishes
      ```json
      {
        "type": "session_complete",
        "final_fitness": 0.92,
        "converged": true,
        "total_iterations": 15,
        "timestamp": "2025-11-18T10:35:12.456Z",
        "session_id": "abc123"
      }
      ```

    - `error`: When an error occurs
      ```json
      {
        "type": "error",
        "message": "Error description",
        "error_type": "OrchestratorError",
        "timestamp": "2025-11-18T10:32:00.789Z",
        "session_id": "abc123"
      }
      ```

    Args:
        websocket: WebSocket connection
        session_id: Session identifier to stream
        session_manager: Session manager dependency

    Example:
        ```javascript
        const ws = new WebSocket('ws://localhost:8000/api/v1/ws/sessions/abc123');
        ws.onmessage = (event) => {
            const data = JSON.parse(event.data);
            console.log(`Event: ${data.type}`, data);
        };
        ```

    Notes:
        - Multiple clients can connect to the same session
        - Events are broadcast to all connected clients
        - Slow clients may drop events (queue has max size of 100)
        - Connection auto-closes after `session_complete` event
    """
    await websocket.accept()
    client_id = str(uuid.uuid4())
    logger.info(f"WebSocket client {client_id} connected to session {session_id}")

    # Verify session exists
    if not await session_manager.session_exists(session_id):
        await websocket.send_json({
            "type": "error",
            "message": f"Session '{session_id}' not found",
            "error_type": "SessionNotFoundError",
            "timestamp": datetime.now().isoformat(),
        })
        await websocket.close()
        return

    # CRITICAL FIX: Check if session already completed
    # If so, send cached final event immediately and close
    session_data = await session_manager.get_session_status(session_id)
    session_status = session_data.get("status", "unknown")

    if session_status == "completed":
        # Session already finished - send cached session_complete event
        final_fitness = session_data.get("current_fitness", 0.0)
        total_iterations = session_data.get("current_iteration", 0)
        converged = session_data.get("converged", False)  # Use actual stored value!

        await websocket.send_json({
            "type": "session_complete",
            "final_fitness": final_fitness,
            "converged": converged,  # NOT hardcoded True - use actual result
            "total_iterations": total_iterations,
            "timestamp": datetime.now().isoformat(),
            "session_id": session_id,
            "note": "Session already completed - this is a cached final event",
        })
        logger.info(
            f"WebSocket client {client_id} connected after completion, "
            f"sent cached final event"
        )
        await websocket.close()
        return

    elif session_status == "failed":
        # Session failed - send error event
        error_message = session_data.get("error", "Session failed")

        await websocket.send_json({
            "type": "error",
            "message": error_message,
            "error_type": "SessionFailedError",
            "timestamp": datetime.now().isoformat(),
            "session_id": session_id,
            "note": "Session already failed - this is a cached error",
        })
        logger.info(
            f"WebSocket client {client_id} connected after failure, "
            f"sent cached error event"
        )
        await websocket.close()
        return

    # Session is running or pending - proceed with real-time streaming
    # Get or create broadcaster for this session
    broadcaster = get_or_create_broadcaster(session_id)
    queue = await broadcaster.add_listener(client_id)

    try:
        # Send events from queue to WebSocket client
        while True:
            event = await queue.get()
            await websocket.send_json(event)

            # Close connection after session completion or error
            if event["type"] in ("session_complete", "error"):
                logger.info(
                    f"WebSocket client {client_id} received {event['type']}, closing connection"
                )
                break

    except WebSocketDisconnect:
        logger.info(f"WebSocket client {client_id} disconnected from session {session_id}")

    except Exception as e:
        logger.error(f"WebSocket error for client {client_id}: {e}", exc_info=True)
        try:
            await websocket.send_json({
                "type": "error",
                "message": str(e),
                "error_type": type(e).__name__,
            })
        except Exception:
            pass  # Client already disconnected

    finally:
        # Cleanup: remove listener and cleanup broadcaster if empty
        broadcaster.remove_listener(client_id)
        cleanup_broadcaster(session_id)
        logger.info(
            f"WebSocket client {client_id} cleanup complete "
            f"(remaining listeners: {len(broadcaster.listeners)})"
        )


@router.post(
    "/sessions/{session_id}/pause",
    response_model=PauseSessionResponse,
    status_code=status.HTTP_200_OK,
    summary="Pause a running balancing session (Day 41)",
    responses={
        200: {"description": "Session paused successfully or already paused (idempotent)"},
        404: {"description": "Session not found"},
        409: {"description": "Session cannot be paused (invalid status)"},
    },
)
async def pause_session(
    session_id: str,
    service: BalancingService = Depends(get_balancing_service),
    session_manager: SessionManager = Depends(get_session_manager),
) -> PauseSessionResponse:
    """Pause a running balancing session.

    This endpoint allows pausing a session mid-execution. The session state
    is persisted to the database, including progressive boundaries and all
    iteration progress.

    **State Transition Validation:**
    - Only sessions with status="running" can be paused
    - Sessions with status="paused" return 200 OK (idempotent, no-op)
    - Sessions with other statuses return 409 Conflict

    **WebSocket Notification:**
    - Broadcasts "session_paused" event to all connected WebSocket clients
    - Clients receive the pause notification before connection closes

    **Database Persistence:**
    - All state (progressive boundaries, checkpoints, metrics) saved to database
    - Session can be resumed later with full state restoration

    Args:
        session_id: UUID of the session to pause
        service: Injected BalancingService dependency
        session_manager: Injected SessionManager dependency

    Returns:
        PauseSessionResponse with session_id, status, iteration, message

    Raises:
        404: Session not found
        409: Session cannot be paused (invalid status transition)

    Example:
        ```bash
        curl -X POST http://localhost:8000/api/v1/sessions/{session_id}/pause
        ```

        Response (200 OK):
        ```json
        {
          "session_id": "550e8400-e29b-41d4-a716-446655440000",
          "status": "paused",
          "iteration": 5,
          "message": "Session paused successfully at iteration 5",
          "timestamp": "2025-11-22T10:30:00Z"
        }
        ```
    """
    from src.service.balancing_service import SessionNotFoundError, BalancingServiceError

    try:
        # Get broadcaster for WebSocket notification
        broadcaster = broadcasters.get(session_id)

        # Pause session (validates state, broadcasts event, persists to DB)
        await service.pause_session(session_id, broadcaster=broadcaster)

        # Get current status for response
        status_dict = await session_manager.get_session_status(session_id)
        current_iteration = status_dict.get("current_iteration", 0)

        return PauseSessionResponse(
            session_id=session_id,
            status="paused",
            iteration=current_iteration,
            message=f"Session paused successfully at iteration {current_iteration}",
        )

    except SessionNotFoundError as e:
        logger.warning(f"Pause failed - session not found: {session_id}")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
    except BalancingServiceError as e:
        # Invalid state transition (e.g., pausing completed session)
        logger.warning(f"Pause failed - invalid state: {e}")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        )


@router.post(
    "/sessions/{session_id}/resume",
    response_model=ResumeSessionResponse,
    status_code=status.HTTP_200_OK,
    summary="Resume a paused balancing session (Day 41)",
    responses={
        200: {"description": "Session resumed successfully or already running (idempotent)"},
        404: {"description": "Session not found"},
        409: {"description": "Session cannot be resumed (invalid status)"},
    },
)
async def resume_session(
    request: Request,
    session_id: str,
    service: BalancingService = Depends(get_balancing_service),
    session_manager: SessionManager = Depends(get_session_manager),
) -> ResumeSessionResponse:
    """Resume a paused balancing session.

    This endpoint restores a paused session from the database and continues
    execution from where it left off. All state (progressive boundaries,
    checkpoints, metrics) is restored from the database.

    **State Transition Validation:**
    - Only sessions with status="paused" can be resumed
    - Sessions with status="running" return 200 OK (idempotent, no-op)
    - Sessions with other statuses return 409 Conflict

    **State Restoration:**
    - Loads full session state from database (including progressive boundaries)
    - Reconstructs BalanceState for orchestrator
    - Continues from iteration N+1 (where N is the last completed iteration)

    **Background Task:**
    - Creates new background task to continue balancing
    - Uses `stream_updates()` with restored state
    - WebSocket clients can connect to receive real-time updates

    Args:
        request: FastAPI request (for access to app.state.active_tasks)
        session_id: UUID of the session to resume
        service: Injected BalancingService dependency
        session_manager: Injected SessionManager dependency

    Returns:
        ResumeSessionResponse with session_id, status, resume_from_iteration, message

    Raises:
        404: Session not found in database
        409: Session cannot be resumed (invalid status transition)

    Example:
        ```bash
        curl -X POST http://localhost:8000/api/v1/sessions/{session_id}/resume
        ```

        Response (200 OK):
        ```json
        {
          "session_id": "550e8400-e29b-41d4-a716-446655440000",
          "status": "running",
          "resume_from_iteration": 6,
          "message": "Session resumed successfully, continuing from iteration 6",
          "timestamp": "2025-11-22T10:35:00Z"
        }
        ```

    Note:
        After resuming, simulations use new random seeds (Monte Carlo variance
        is acceptable and helps exploration). Progressive boundaries and all
        deterministic state are preserved exactly.
    """
    from src.service.balancing_service import SessionNotFoundError, BalancingServiceError

    try:
        # Resume session (validates state, loads from DB, re-registers)
        await service.resume_session(session_id)

        # Get resumed status
        status_dict = await session_manager.get_session_status(session_id)
        current_iteration = status_dict.get("current_iteration", 0)
        resume_from_iteration = current_iteration + 1

        # Create background task to continue balancing
        task = asyncio.create_task(
            run_balancing_background(session_id, service, session_manager)
        )
        request.app.state.active_tasks[session_id] = task

        logger.info(
            f"Session {session_id} resumed, created background task "
            f"(continuing from iteration {resume_from_iteration})"
        )

        return ResumeSessionResponse(
            session_id=session_id,
            status="running",
            resume_from_iteration=resume_from_iteration,
            message=f"Session resumed successfully, continuing from iteration {resume_from_iteration}",
        )

    except SessionNotFoundError as e:
        logger.warning(f"Resume failed - session not found: {session_id}")
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e),
        )
    except BalancingServiceError as e:
        # Invalid state transition (e.g., resuming completed session)
        logger.warning(f"Resume failed - invalid state: {e}")
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(e),
        )
