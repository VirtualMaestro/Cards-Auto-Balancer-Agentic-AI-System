"""
Core balancing service for card balancing sessions.

This module provides the main business logic layer that orchestrates the multi-agent
card balancing workflow, manages sessions, and integrates with the database layer.
"""

import importlib
import logging
from collections.abc import AsyncGenerator
from datetime import datetime
from typing import Any, cast

from typing_extensions import NotRequired, TypedDict

from sqlalchemy.ext.asyncio import AsyncSession

from src import config
from src.orchestration.errors import OrchestratorError
from src.orchestration.llm_client import LLMError
from src.orchestration.graph import run_multiagent_orchestrator_streaming
from src.orchestration.types import AgentType
from src.orchestration.state import BalanceState, BalanceStateDict, IterationLog, Metrics
from src.api.broadcast import SessionBroadcaster
from src.database.models import IterationRecord
from src.database.repository import SessionRepository
from src.models.card import Card
from src.models.game_state import BalanceGoals, GameConfig
from src.plugins.protocol import GamePlugin
from src.service.export_service import ExportService
from src.service.session_manager import SessionManager

# Import plugins package to trigger auto-registration
_plugins_module = importlib.import_module("src.plugins")
del _plugins_module

logger = logging.getLogger(__name__)

AGENT_DISPLAY_NAMES = {
    AgentType.COST_ADJUSTMENT.value: "Cost Adjustment Specialist",
    AgentType.STATS_BALANCING.value: "Stats Balancing Specialist",
    AgentType.ARCHETYPE_SPECIFIC.value: "Archetype Balance Specialist",
    AgentType.GLOBAL_SCALING.value: "Global Scaling Specialist",
    AgentType.EFFECTS_SPECIALIST.value: "Effects Optimization Specialist",
}


def _agent_name_from_id(agent_id: str) -> str:
    """Return human-readable agent name for a stored agent_id."""
    if not agent_id:
        return "Unknown Agent"
    if agent_id in AGENT_DISPLAY_NAMES:
        return AGENT_DISPLAY_NAMES[agent_id]
    # Fallback: title-case the identifier
    return agent_id.replace("_", " ").title()


class BalancingServiceError(Exception):
    """Base exception for balancing service errors."""

    pass


class SessionNotFoundError(BalancingServiceError):
    """Raised when session ID not found."""

    pass


class _SessionData(TypedDict):
    cards: list[Card]
    game_config: GameConfig
    balance_goals: BalanceGoals
    max_iterations: int
    game_name: str
    resumed_state: NotRequired[BalanceState | None]


class BalancingService:
    """Core business logic for card balancing.

    This service provides the main API for balancing operations, managing sessions,
    and coordinating between the UI, orchestrator, and database layers.

    Attributes:
        session_manager: In-memory session tracking
        repository: Database persistence (optional, None = no persistence)

    Example:
        ```python
        # Initialize with database
        async with get_db_session() as db:
            service = BalancingService(db_session=db)
            session_id = await service.start_session(
                cards=cards,
                game_config=game_config,
                balance_goals=goals,
                max_iterations=20,
            )

            # Stream updates
            async for state in service.stream_updates(session_id):
                print(f"Iteration {state['iteration']}: {state['fitness_score']:.3f}")

            # Export results
            csv_path = await service.export_csv(session_id)
            report_path = await service.export_diagnostic_report(session_id)
        ```
    """

    def __init__(
        self,
        session_manager: SessionManager | None = None,
        results_cache: dict[str, BalanceStateDict] | None = None,
        db_session: AsyncSession | None = None,
    ) -> None:
        """Initialize BalancingService.

        Args:
            session_manager: Optional SessionManager instance. If None, creates new one.
                           For API use, pass singleton instance to share state.
            results_cache: Optional results cache dict (session_id -> BalanceStateDict).
                         If None, creates new one. For API use, pass global cache to
                         share state across requests.
            db_session: Optional async database session for persistence.
                       If None, service runs without database logging.
        """
        self.session_manager: SessionManager = (
            session_manager if session_manager is not None else SessionManager()
        )
        self.repository: SessionRepository | None = (
            SessionRepository(db_session) if db_session else None
        )

        # Cache for session data (cards, config, goals)
        self._session_data: dict[str, _SessionData] = {}

        # Cache for completed session results
        # Use injected cache if provided (for API), otherwise create new one
        self._session_results: dict[str, BalanceStateDict] = (
            results_cache if results_cache is not None else {}
        )

    async def start_session(
        self,
        cards: list[Card],
        game_config: GameConfig,
        balance_goals: BalanceGoals,
        max_iterations: int = 20,
        user_id: str | None = None,
        game_name: str = "hearthstone",
    ) -> str:
        """Initialize a new balancing session.

        Args:
            cards: List of Card objects to balance
            game_config: GameRules configuration
            balance_goals: BalanceGoals to optimize for
            max_iterations: Maximum iterations (default: 20)
            user_id: Optional user identifier
            game_name: Game plugin to use (default: "hearthstone")

        Returns:
            Session ID (UUID string)

        Raises:
            BalancingServiceError: If session creation fails
            ValueError: If cards list is empty, invalid, or game_name unknown

        Example:
            ```python
            session_id = await service.start_session(
                cards=load_cards_from_csv("cards.csv"),
                game_config=GameRules(...),
                balance_goals=BalanceGoals(...),
                max_iterations=20,
                user_id="user_123",
                game_name="hearthstone",
            )
            ```
        """
        # Validate inputs
        if not cards:
            raise ValueError("Cards list cannot be empty")
        if max_iterations < 1:
            raise ValueError("max_iterations must be at least 1")

        # Load and validate plugin
        from src.plugins.registry import PluginRegistry

        try:
            plugin = cast(GamePlugin, PluginRegistry.get(game_name))
        except KeyError as e:
            available_games = [g["game_id"] for g in PluginRegistry.list_games()]
            raise ValueError(
                f"Unknown game '{game_name}'. Available games: {available_games}"
            ) from e

        # Validate all cards with plugin
        invalid_cards: list[str] = []
        for card in cards:
            is_valid, error_msg = plugin.validate_card(card)
            if not is_valid:
                invalid_cards.append(f"{card.name}: {error_msg or 'Unknown error'}")

        if invalid_cards:
            raise ValueError(
                f"Invalid cards for {game_name}:\n" + "\n".join(f"  - {err}" for err in invalid_cards)
            )

        # Generate session ID
        session_id = SessionManager.generate_session_id()

        logger.info(
            f"Starting new session {session_id}: {len(cards)} cards, "
            f"game={game_name}, max_iterations={max_iterations}"
        )

        # Store session data for later retrieval
        self._session_data[session_id] = {
            "cards": cards,
            "game_config": game_config,
            "balance_goals": balance_goals,
            "max_iterations": max_iterations,
            "game_name": game_name,  # Store for retrieval/export
        }

        # Register session in memory
        await self.session_manager.register_session(
            session_id=session_id,
            metadata={
                "user_id": user_id,
                "status": "initialized",
                "created_at": datetime.now(),
                "num_cards": len(cards),
                "max_iterations": max_iterations,
                "current_iteration": 0,
                "current_fitness": 0.0,  # Fixed: use current_fitness to match API schema
                "game_name": game_name,  # Store for API responses
            },
        )

        # Create session in database (if repository available)
        if self.repository:
            try:
                _ = await self.repository.create_session(
                    session_id=session_id,
                    user_id=user_id,
                    game_rules=game_config.model_dump(),
                    balance_goals=balance_goals.model_dump(),
                    original_cards=[card.model_dump() for card in cards],
                    max_iterations=max_iterations,
                )
                logger.info(f"Session {session_id} persisted to database")
            except Exception as e:
                logger.error(f"Failed to persist session to database: {e}")
                # Continue without database persistence

        return session_id

    async def stream_updates(
        self,
        session_id: str,
        broadcaster: SessionBroadcaster | None = None,
    ) -> AsyncGenerator[BalanceStateDict, None]:
        """Stream real-time updates from balancing session.

        This method runs the multi-agent orchestrator and yields state updates
        after each iteration. It also logs progress to the database if available.

        If a broadcaster is provided, iteration updates are also broadcast to
        WebSocket clients (non-blocking).

        Args:
            session_id: Session identifier
            broadcaster: Optional SessionBroadcaster for WebSocket streaming

        Yields:
            BalanceStateDict after each iteration

        Raises:
            SessionNotFoundError: If session_id not found
            OrchestratorError: If orchestration fails
            BalancingServiceError: If the LLM is unavailable

        Example:
            ```python
            async for state in service.stream_updates(session_id):
                print(f"Iteration {state['iteration']}: {state['fitness_score']:.3f}")
                # Update UI here
            ```
        """
        # Retrieve session data
        if session_id not in self._session_data:
            raise SessionNotFoundError(f"Session {session_id} not found")

        session_data = self._session_data[session_id]
        cards = session_data["cards"]
        game_config = session_data["game_config"]
        balance_goals = session_data["balance_goals"]
        max_iterations = session_data["max_iterations"]
        # Verify session exists
        if not await self.session_manager.session_exists(session_id):
            raise SessionNotFoundError(f"Session {session_id} not found")

        logger.info(f"Starting orchestration stream for session {session_id}")

        # Update session status to running
        await self.session_manager.update_session_status(
            session_id,
            {"status": "running"},
        )

        # Check if this is a resumed session (has resumed_state)
        resumed_state = session_data.get("resumed_state")
        if resumed_state is not None:
            logger.info(f"Continuing session {session_id} from iteration {resumed_state.iteration}")

        # Create orchestrator stream and ensure proper cleanup
        # If resuming, pass the resumed state to continue from where it left off
        orchestrator_stream = run_multiagent_orchestrator_streaming(
            cards=cards,
            game_config=game_config,
            balance_goals=balance_goals,
            max_iterations=max_iterations,
            initial_state=resumed_state,  # None for new sessions, BalanceState for resumed sessions
        )

        # Initialize state (will be set by orchestrator stream)
        state: BalanceStateDict | None = None

        try:
            # Stream from multi-agent orchestrator
            async for state in orchestrator_stream:
                # Update in-memory session status
                await self.session_manager.update_session_status(
                    session_id,
                    {
                        "current_iteration": state.get("iteration", 0),
                        "current_fitness": state.get("fitness_score", 0.0),  # Fixed: use current_fitness to match API schema
                        "converged": state.get("converged", False),
                    },
                )

                # Log to database (if repository available)
                if self.repository:
                    try:
                        await self._log_iteration_to_db(session_id, state)
                    except Exception as e:
                        logger.error(f"Failed to log iteration to database: {e}")
                        # Continue without database logging

                # Broadcast to WebSocket clients (if broadcaster provided)
                if broadcaster is not None:
                    try:
                        await broadcaster.broadcast({
                            "type": "iteration_update",
                            "iteration": state.get("iteration", 0),
                            "fitness_score": state.get("fitness_score", 0.0),
                            "converged": state.get("converged", False),
                            "current_metrics": state.get("current_metrics"),
                        })
                    except Exception as e:
                        logger.error(f"Failed to broadcast iteration update: {e}")
                        # Continue without WebSocket broadcast

                # Yield state to caller (UI/API)
                yield state

            # Only proceed if we got at least one state update
            if state is not None:
                # Store final state in cache
                self._session_results[session_id] = state

                # Update session as completed
                await self.session_manager.update_session_status(
                    session_id,
                    {"status": "completed"},
                )

                if self.repository:
                    try:
                        await self.repository.complete_session(
                            session_id=session_id,
                            balanced_cards=[card.model_dump() for card in state.get("current_cards", [])],
                            final_fitness=state.get("fitness_score", 0.0),
                            converged=state.get("converged", False),
                        )
                    except Exception as e:
                        logger.error(f"Failed to mark session complete in database: {e}")

                # Broadcast session completion (if broadcaster provided)
                if broadcaster is not None:
                    try:
                        await broadcaster.broadcast({
                            "type": "session_complete",
                            "final_fitness": state.get("fitness_score", 0.0),
                            "converged": state.get("converged", False),
                            "total_iterations": state.get("iteration", 0),
                        })
                    except Exception as e:
                        logger.error(f"Failed to broadcast session completion: {e}")

                logger.info(
                    f"Session {session_id} completed: "
                    f"fitness {state.get('fitness_score', 0):.3f}, "
                    f"iterations {state.get('iteration', 0)}"
                )
            else:
                logger.warning(f"Session {session_id} completed with no state updates")

        except Exception as e:
            # Technical details go to the log only
            message = e.user_message if isinstance(e, LLMError) else str(e)

            # Mark session as failed
            await self.session_manager.update_session_status(
                session_id,
                {"status": "failed", "error": message},
            )

            # Broadcast error (if broadcaster provided)
            if broadcaster is not None:
                try:
                    await broadcaster.broadcast({
                        "type": "error",
                        "message": message,
                        "error_type": type(e).__name__,
                    })
                except Exception as broadcast_error:
                    logger.error(f"Failed to broadcast error: {broadcast_error}")

            logger.error(f"Session {session_id} failed: {e}", exc_info=True)
            if isinstance(e, LLMError):
                raise BalancingServiceError(message) from e
            raise OrchestratorError(f"Balancing failed: {e}") from e

        finally:
            # CRITICAL: Properly close the orchestrator async generator
            # This prevents "Task was destroyed but it is pending" errors
            try:
                await orchestrator_stream.aclose()
                logger.debug(f"Orchestrator stream closed for session {session_id}")
            except Exception as e:
                logger.debug(f"Error closing orchestrator stream: {e}")

    async def get_results(self, session_id: str) -> BalanceStateDict:
        """Retrieve final balancing results.

        Args:
            session_id: Session identifier

        Returns:
            Final BalanceStateDict

        Raises:
            SessionNotFoundError: If session not found
            BalancingServiceError: If session not completed

        Example:
            ```python
            results = await service.get_results(session_id)
            final_cards = results["current_cards"]
            final_fitness = results["fitness_score"]
            ```
        """
        # Check in-memory cache first
        if session_id in self._session_results:
            return self._session_results[session_id]

        # Check if session exists
        if not await self.session_manager.session_exists(session_id):
            raise SessionNotFoundError(f"Session {session_id} not found")

        # Check status
        status_dict = await self.session_manager.get_session_status(session_id)
        if status_dict["status"] != "completed":
            raise BalancingServiceError(
                f"Session {session_id} not completed (status: {status_dict['status']})"
            )

        # If repository available, try to fetch from database
        if self.repository:
            db_session = await self.repository.get_session(session_id)
            if db_session and db_session.final_cards:
                # Reconstruct state from database
                return self._reconstruct_state_from_db(db_session)

        raise BalancingServiceError(f"No results available for session {session_id}")

    async def export_csv(
        self,
        session_id: str,
        filename: str | None = None,
        output_dir: str | None = None,
    ) -> str:
        """Export balanced cards to CSV.

        Args:
            session_id: Session identifier
            filename: Optional custom filename
            output_dir: Output directory (default: from config.CSV_EXPORT_DIR)

        Returns:
            Absolute path to exported CSV file

        Raises:
            SessionNotFoundError: If session not found
            BalancingServiceError: If session not completed

        Example:
            ```python
            csv_path = await service.export_csv(session_id)
            # Returns: "outputs/balanced_cards_2024-11-10_143022.csv"
            ```
        """
        # Get results
        results = await self.get_results(session_id)
        cards = results.get("current_cards", [])

        # Get game_name from session data (for plugin-specific export)
        session_data = self._session_data.get(session_id)
        if session_data:
            game_name = session_data.get("game_name", "hearthstone")
        else:
            # Fallback: retrieve from session manager
            manager_data = await self.session_manager.get_session_status(session_id)
            game_name = manager_data.get("game_name", "hearthstone")

        # Use config default if not specified
        if output_dir is None:
            output_dir = config.CSV_EXPORT_DIR

        # Export using ExportService with appropriate plugin
        return ExportService.export_csv(
            cards=cards,
            filename=filename,
            output_dir=output_dir,
            game_name=game_name,  # Use game-specific format
        )

    async def export_diagnostic_report(
        self,
        session_id: str,
        filename: str | None = None,
        output_dir: str | None = None,
    ) -> str:
        """Generate and export diagnostic report.

        Args:
            session_id: Session identifier
            filename: Optional custom filename
            output_dir: Output directory (default: from config.REPORT_EXPORT_DIR)

        Returns:
            Absolute path to exported report file

        Raises:
            SessionNotFoundError: If session not found
            BalancingServiceError: If session not completed

        Example:
            ```python
            report_path = await service.export_diagnostic_report(session_id)
            # Returns: "reports/diagnostic_report_2024-11-10_143022.md"
            ```
        """
        # Get results
        results = await self.get_results(session_id)

        # Convert BalanceStateDict to BalanceState for report generation
        from src.orchestration.state import BalanceState

        state = BalanceState(**results)

        # Use config default if not specified
        if output_dir is None:
            output_dir = config.REPORT_EXPORT_DIR

        # Export using ExportService
        return ExportService.export_diagnostic_report(
            state=state,
            filename=filename,
            output_dir=output_dir,
        )

    async def cleanup_session(self, session_id: str) -> None:
        """Clean up session from in-memory tracking.

        Args:
            session_id: Session identifier to clean up

        Note:
            This only removes from in-memory cache. Database records are preserved.
        """
        await self.session_manager.cleanup_session(session_id)
        self._session_results.pop(session_id, None)
        self._session_data.pop(session_id, None)
        logger.info(f"Cleaned up session {session_id}")

    async def pause_session(
        self,
        session_id: str,
        broadcaster: SessionBroadcaster | None = None,
    ) -> None:
        """Pause a running balancing session (Day 41).

        Validates that session is running, broadcasts pause event to WebSocket clients,
        and marks session as paused in database.

        Args:
            session_id: Session identifier to pause
            broadcaster: Optional SessionBroadcaster for WebSocket notification

        Raises:
            SessionNotFoundError: If session not found
            BalancingServiceError: If session is not in "running" state (409 Conflict)

        Example:
            ```python
            await service.pause_session(session_id, broadcaster=ws_broadcaster)
            ```
        """
        # Check if session exists
        if not await self.session_manager.session_exists(session_id):
            raise SessionNotFoundError(f"Session {session_id} not found")

        # Get current status
        status_dict = await self.session_manager.get_session_status(session_id)
        current_status = status_dict.get("status")

        # Validate state transition (only "running" can pause)
        if current_status == "paused":
            # Idempotent - already paused, do nothing
            logger.info(f"Session {session_id} already paused (idempotent no-op)")
            return
        elif current_status != "running":
            raise BalancingServiceError(
                f"Cannot pause session {session_id} with status '{current_status}' "
                f"(only 'running' sessions can be paused)"
            )

        logger.info(f"Pausing session {session_id}")

        # Broadcast pause event to WebSocket clients BEFORE status change
        if broadcaster is not None:
            try:
                current_iteration = status_dict.get("current_iteration", 0)
                await broadcaster.broadcast({
                    "type": "session_paused",
                    "session_id": session_id,
                    "iteration": current_iteration,
                    "message": f"Session paused at iteration {current_iteration}",
                })
                logger.debug(f"Broadcasted pause event for session {session_id}")
            except Exception as e:
                logger.error(f"Failed to broadcast pause event: {e}")
                # Continue with pause even if broadcast fails

        # Update session status to "paused"
        await self.session_manager.update_session_status(
            session_id,
            {"status": "paused"},
        )

        # Mark as paused in database (if repository available)
        if self.repository:
            try:
                from datetime import datetime, timezone
                from sqlalchemy import update
                from src.database.models import BalancingSession

                await self.repository.db.execute(
                    update(BalancingSession)
                    .where(BalancingSession.id == session_id)
                    .values(
                        status="paused",
                        updated_at=datetime.now(timezone.utc),
                    )
                )
                await self.repository.db.commit()
                logger.info(f"Session {session_id} marked as paused in database")
            except Exception as e:
                logger.error(f"Failed to update session status in database: {e}")
                # Continue - in-memory status is already updated

        logger.info(f"Session {session_id} successfully paused")

    async def resume_session(
        self,
        session_id: str,
        broadcaster: SessionBroadcaster | None = None,
    ) -> None:
        """Resume a paused balancing session (Day 41).

        Validates that session is paused, loads state from database,
        reconstructs BalanceState, and creates new background task to continue.

        Args:
            session_id: Session identifier to resume
            broadcaster: Optional SessionBroadcaster for WebSocket streaming

        Raises:
            SessionNotFoundError: If session not found in database
            BalancingServiceError: If session is not in "paused" state (409 Conflict)

        Example:
            ```python
            await service.resume_session(session_id, broadcaster=ws_broadcaster)
            # Session continues from where it was paused
            ```

        Note:
            This method restores full progressive boundaries state from database.
            Simulations use new random seeds (Monte Carlo variance acceptable).
        """
        # Verify repository exists (required for resume)
        if not self.repository:
            raise BalancingServiceError(
                "Resume capability requires database persistence (no repository configured)"
            )

        # Load session from database
        db_session = await self.repository.get_session(session_id)
        if db_session is None:
            raise SessionNotFoundError(f"Session {session_id} not found in database")

        # Get status as string (not SQLAlchemy column)
        session_status = str(db_session.status)

        # Validate state transition (only "paused" can resume)
        if session_status == "running":
            # Idempotent - already running, do nothing
            logger.info(f"Session {session_id} already running (idempotent no-op)")
            return
        elif session_status != "paused":
            raise BalancingServiceError(
                f"Cannot resume session {session_id} with status '{session_status}' "
                f"(only 'paused' sessions can be resumed)"
            )

        logger.info(
            f"Resuming session {session_id} from iteration {db_session.current_iteration}"
        )

        # Reconstruct state from database (including progressive boundaries)
        state_dict = self._reconstruct_state_from_db(db_session)

        # Restore session data for stream_updates()
        from src.models.game_state import GameConfig, BalanceGoals
        from src.orchestration.state import BalanceState

        # Convert state_dict to BalanceState for resuming orchestrator
        resumed_state = BalanceState(
            current_cards=state_dict["current_cards"],
            original_cards=state_dict["original_cards"],
            game_config=GameConfig(**state_dict["game_config"]) if isinstance(state_dict["game_config"], dict) else state_dict["game_config"],
            balance_goals=BalanceGoals(**state_dict["balance_goals"]) if isinstance(state_dict["balance_goals"], dict) else state_dict["balance_goals"],
            iteration=state_dict["iteration"],
            max_iterations=state_dict["max_iterations"],
            current_metrics=state_dict.get("current_metrics"),
            fitness_score=state_dict["fitness_score"],
            history=state_dict.get("history", []),
            converged=state_dict.get("converged", False),
            reasoning_log=state_dict.get("reasoning_log", []),
            # Progressive boundaries
            current_min_ratio=state_dict.get("current_min_ratio", config.DEFAULT_MIN_RATIO),
            current_max_ratio=state_dict.get("current_max_ratio", config.DEFAULT_MAX_RATIO),
            iterations_since_last_modification=state_dict.get("iterations_since_last_modification", 0),
            boundary_change_history=state_dict.get("boundary_change_history", []),
            outlier_boundaries=state_dict.get("outlier_boundaries", {}),
            # Multi-agent tracking
            selected_agent_history=state_dict.get("selected_agent_history", []),
            # Oscillation prevention
            banned_modifications=set(tuple(x) if isinstance(x, list) else x for x in state_dict.get("banned_modifications", [])),
            banned_until_iteration=state_dict.get("banned_until_iteration", {}),
            oscillation_strikes=state_dict.get("oscillation_strikes", {}),
        )

        self._session_data[session_id] = {
            "cards": state_dict["current_cards"],
            "game_config": GameConfig(**state_dict["game_config"]) if isinstance(state_dict["game_config"], dict) else state_dict["game_config"],
            "balance_goals": BalanceGoals(**state_dict["balance_goals"]) if isinstance(state_dict["balance_goals"], dict) else state_dict["balance_goals"],
            "max_iterations": state_dict["max_iterations"],
            "game_name": "hearthstone",  # TODO: Store game_name in DB for multi-game support
            "resumed_state": resumed_state,  # Store full state for resuming orchestrator
        }

        # Re-register session in SessionManager
        await self.session_manager.register_session(
            session_id=session_id,
            metadata={
                "user_id": db_session.user_id,
                "status": "running",  # Will be updated immediately by stream_updates
                "created_at": db_session.created_at,
                "num_cards": len(state_dict["current_cards"]),
                "max_iterations": state_dict["max_iterations"],
                "current_iteration": state_dict["iteration"],
                "fitness_score": state_dict["fitness_score"],
                "game_name": "hearthstone",
            },
        )

        # Update database status to "running"
        from datetime import datetime, timezone
        from sqlalchemy import update
        from src.database.models import BalancingSession

        await self.repository.db.execute(
            update(BalancingSession)
            .where(BalancingSession.id == session_id)
            .values(
                status="running",
                updated_at=datetime.now(timezone.utc),
            )
        )
        await self.repository.db.commit()

        logger.info(
            f"Session {session_id} resumed successfully - ready to continue from iteration {state_dict['iteration'] + 1}"
        )

        # NOTE: The actual continuation logic will be handled by run_multiagent_orchestrator_streaming()
        # with initial_state parameter (Phase 3). For now, resume just prepares the session.
        # API endpoint will call stream_updates() which will need orchestrator enhancement.

    async def _log_iteration_to_db(
        self, session_id: str, state: BalanceStateDict
    ) -> None:
        """Log iteration to database.

        Args:
            session_id: Session identifier
            state: Current state after iteration
        """
        if not self.repository:
            return

        iteration = state.get("iteration", 0)
        fitness = state.get("fitness_score", 0.0)

        # Prepare progressive boundaries for persistence (Day 41)
        progressive_boundaries_data = {
            "current_min_ratio": state.get("current_min_ratio"),
            "current_max_ratio": state.get("current_max_ratio"),
            "outlier_boundaries": state.get("outlier_boundaries", {}),
            "boundary_change_history": state.get("boundary_change_history", []),
        }

        best_fitness_window_data = state.get("best_fitness_window", [])
        iterations_since_last_mod = state.get("iterations_since_last_modification", 0)

        # Update session progress with boundaries (Day 41)
        await self.repository.update_session_progress(
            session_id=session_id,
            iteration=iteration,
            fitness=fitness,
            converged=state.get("converged", False),
            stuck_counter=state.get("stuck_counter", 0),
            progressive_boundaries=progressive_boundaries_data,
            best_fitness_window=best_fitness_window_data,
            iterations_since_last_modification=iterations_since_last_mod,
        )

        # Extract selected agent information from reasoning_log
        reasoning_log = state.get("reasoning_log", [])
        selected_agent_id = "unknown"
        reasoning_text = ""
        modifications: list[dict[str, Any]] = []

        if reasoning_log and len(reasoning_log) > 0:
            latest_log = reasoning_log[-1]
            selected_agent_id = str(latest_log.get("selected_agent", "unknown"))
            reasoning_text = str(latest_log.get("selection_reasoning", ""))

            # Find the selected proposal to get reasoning
            all_proposals_obj = latest_log.get("all_proposals", [])
            if isinstance(all_proposals_obj, list):
                for proposal in all_proposals_obj:
                    if isinstance(proposal, dict) and proposal.get("agent_id") == selected_agent_id:
                        reasoning_text = str(proposal.get("reasoning", reasoning_text))
                        break

        # Get modifications from history if available
        history = state.get("history", [])
        if history:
            last_history_entry = history[-1]
            modifications = last_history_entry.get("actions", [])

        # Convert metrics to dict if it's a TypedDict
        metrics_dict: dict[str, Any] = {}
        current_metrics = state.get("current_metrics")
        if current_metrics is not None:
            if isinstance(current_metrics, dict):
                metrics_dict = dict(current_metrics)
            else:
                # Convert TypedDict to regular dict
                metrics_dict = {
                    "aggro_wr": current_metrics.get("aggro_wr", 0.0),  # type: ignore
                    "control_wr": current_metrics.get("control_wr", 0.0),  # type: ignore
                    "midrange_wr": current_metrics.get("midrange_wr", 0.0),  # type: ignore
                    "avg_turns": current_metrics.get("avg_turns", 0.0),  # type: ignore
                }

        # Log iteration details
        await self.repository.log_iteration(
            session_id=session_id,
            iteration=iteration,
            cards_snapshot=[card.model_dump() for card in state.get("current_cards", [])],
            fitness_score=fitness,
            metrics=metrics_dict,
            selected_agent_id=selected_agent_id,
            reasoning=reasoning_text,
            modifications=modifications,
        )

        # Log agent proposals (if available in state)
        if reasoning_log and len(reasoning_log) > 0:
            latest_log = reasoning_log[-1]
            evaluated_proposals_obj = latest_log.get("evaluated_proposals", [])
            all_proposals_obj = latest_log.get("all_proposals", [])

            # Ensure we have lists
            if not isinstance(evaluated_proposals_obj, list):
                evaluated_proposals_obj = []
            if not isinstance(all_proposals_obj, list):
                all_proposals_obj = []

            # Map evaluated proposals to include full data
            for eval_data in evaluated_proposals_obj:
                if not isinstance(eval_data, dict):
                    continue

                agent_id = str(eval_data.get("agent_id", "unknown"))

                # Find full proposal data for reasoning and confidence
                proposal_data = None
                for p in all_proposals_obj:
                    if isinstance(p, dict) and p.get("agent_id") == agent_id:
                        proposal_data = p
                        break

                if not proposal_data:
                    continue

                try:
                    await self.repository.log_agent_proposal(
                        session_id=session_id,
                        iteration=iteration,
                        agent_id=agent_id,
                        proposed_changes=[],  # Not stored in reasoning_log, would need proposals reference
                        predicted_fitness=float(eval_data.get("predicted_fitness", 0.0)),
                        reasoning=str(proposal_data.get("reasoning", "")),
                        confidence=float(proposal_data.get("confidence", 0.0)),
                        was_selected=(agent_id == selected_agent_id),
                        actual_fitness=float(eval_data.get("actual_fitness", 0.0)) if eval_data.get("actual_fitness") is not None else None,
                    )
                except Exception as e:
                    logger.error(f"Failed to log agent proposal: {e}")

    def _reconstruct_state_from_db(self, db_session: Any) -> BalanceStateDict:
        """Reconstruct BalanceStateDict from database session (Day 41 - enhanced).

        Args:
            db_session: BalancingSession from database

        Returns:
            BalanceStateDict reconstructed from database with full progressive boundaries
        """
        from src.models.card import Card
        from src import config

        # Restore progressive boundaries from DB (Day 41)
        if db_session.progressive_boundaries:
            boundaries = db_session.progressive_boundaries
            current_min_ratio = boundaries.get("current_min_ratio", config.DEFAULT_MIN_RATIO)
            current_max_ratio = boundaries.get("current_max_ratio", config.DEFAULT_MAX_RATIO)
            outlier_boundaries = boundaries.get("outlier_boundaries", {})
            boundary_change_history = boundaries.get("boundary_change_history", [])
        else:
            # Fallback to defaults if not stored
            current_min_ratio = config.DEFAULT_MIN_RATIO
            current_max_ratio = config.DEFAULT_MAX_RATIO
            outlier_boundaries = {}
            boundary_change_history = []

        # Restore best fitness window from DB (Day 41)
        best_fitness_window = db_session.best_fitness_window or []

        # Restore iterations_since_last_modification from DB (Day 41)
        iterations_since_last_modification = db_session.iterations_since_last_modification

        iteration_records: list[IterationRecord] = sorted(
            list(db_session.iterations or []),
            key=lambda record: record.iteration or 0,
        )

        history_entries: list[IterationLog] = []
        reasoning_entries: list[dict[str, Any]] = []
        selected_agent_history: list[str] = []
        latest_metrics: Metrics | None = None

        for record in iteration_records:
            iteration_attr = getattr(record, "iteration", None)
            iteration_value = int(cast(int | None, iteration_attr) or 0)

            agent_attr = getattr(record, "selected_agent_id", None)
            agent_id = str(cast(str | None, agent_attr) or "unknown")
            agent_name = _agent_name_from_id(agent_id)

            metrics_attr = getattr(record, "metrics", None)
            metrics_raw = cast(dict[str, Any] | None, metrics_attr) or {}
            metrics_typed: Metrics = {
                "aggro_wr": float(metrics_raw.get("aggro_wr", 0.0)),
                "control_wr": float(metrics_raw.get("control_wr", 0.0)),
                "midrange_wr": float(metrics_raw.get("midrange_wr", 0.0)),
                "avg_turns": float(metrics_raw.get("avg_turns", 0.0)),
            }
            latest_metrics = metrics_typed

            modifications_attr = getattr(record, "modifications", None)
            modifications_raw = cast(list[dict[str, Any]] | None, modifications_attr) or []
            action_entries: list[dict[str, str]] = []
            for change in modifications_raw:
                if not isinstance(change, dict):
                    continue
                card_name = str(change.get("card") or change.get("card_name") or "")
                change_type = str(
                    change.get("type")
                    or change.get("parameter")
                    or change.get("stat")
                    or ""
                )
                old_value = str(change.get("old_value", change.get("old", "")))
                new_value = str(change.get("new_value", change.get("new", "")))
                action_entries.append(
                    {
                        "card": card_name,
                        "type": change_type,
                        "old_value": old_value,
                        "new_value": new_value,
                    }
                )

            reasoning_attr = getattr(record, "reasoning", None)
            reasoning_text = str(cast(str | None, reasoning_attr) or "")
            fitness_attr = getattr(record, "fitness_score", None)
            fitness_value = float(cast(float | None, fitness_attr) or 0.0)

            metrics_for_history: dict[str, float] = {
                "aggro_wr": metrics_typed["aggro_wr"],
                "control_wr": metrics_typed["control_wr"],
                "midrange_wr": metrics_typed["midrange_wr"],
                "avg_turns": metrics_typed["avg_turns"],
            }

            history_entry: IterationLog = {
                "iteration": iteration_value,
                "actions": action_entries,
                "reasoning": reasoning_text,
                "strategy": agent_name,
                "fitness_score": fitness_value,
                "metrics": metrics_for_history,
            }
            history_entries.append(history_entry)

            selected_agent_history.append(agent_id)

            proposed_changes: list[dict[str, str]] = []
            for change in action_entries:
                proposed_changes.append(
                    {
                        "card": change.get("card", ""),
                        "type": change.get("type", ""),
                        "old_value": change.get("old_value", ""),
                        "new_value": change.get("new_value", ""),
                    }
                )

            reasoning_entries.append(
                {
                    "iteration": iteration_value,
                    "selected_agent": agent_id,
                    "selected_agent_name": agent_name,
                    "selection_reasoning": reasoning_text,
                    "selected_metrics": metrics_typed,
                    "fitness_score": fitness_value,
                    "all_proposals": [
                        {
                            "agent_id": agent_id,
                            "agent_name": agent_name,
                            "predicted_fitness": fitness_value,
                            "confidence": 0.0,
                            "num_changes": len(proposed_changes),
                            "reasoning": reasoning_text,
                            "proposed_changes": proposed_changes,
                        }
                    ],
                    "evaluated_proposals": [
                        {
                            "agent_id": agent_id,
                            "agent_name": agent_name,
                            "predicted_fitness": fitness_value,
                            "actual_fitness": fitness_value,
                            "prediction_error": 0.0,
                            "metrics": metrics_typed,
                        }
                    ],
                }
            )

        return {
            # Core fields
            "iteration": db_session.current_iteration or 0,
            "max_iterations": db_session.max_iterations,
            "fitness_score": db_session.current_fitness or 0.0,
            "converged": db_session.converged or False,
            "current_cards": [Card(**card_dict) for card_dict in (db_session.balanced_cards or db_session.original_cards)],
            "original_cards": [Card(**card_dict) for card_dict in db_session.original_cards],
            "game_config": db_session.game_rules,
            "balance_goals": db_session.balance_goals,

            # Simulation / iteration history reconstructed from iteration records
            "current_metrics": latest_metrics,
            "history": history_entries,

            # Agent reasoning (not stored in full detail)
            "agent_strategy": "MULTI_AGENT",
            "next_action": "",

            # Stopping conditions
            "stuck_counter": db_session.stuck_counter or 0,
            "stopping_reason": "",  # Will be populated on resume

            # Regression detection (Day 41 - restored from DB)
            "best_fitness_window": best_fitness_window,
            "best_checkpoint_fitness": db_session.best_checkpoint_fitness or 0.0,
            "best_checkpoint_cards": [Card(**card_dict) for card_dict in db_session.best_checkpoint_cards] if db_session.best_checkpoint_cards else None,

            # Progressive boundaries (Day 41 - restored from DB)
            "current_min_ratio": current_min_ratio,
            "current_max_ratio": current_max_ratio,
            "iterations_since_last_modification": iterations_since_last_modification,
            "boundary_change_history": boundary_change_history,
            "outlier_boundaries": outlier_boundaries,

            # Multi-agent orchestrator tracking (reconstruct from IterationRecord if needed)
            "selected_agent_history": selected_agent_history,
            "reasoning_log": reasoning_entries,
        }
