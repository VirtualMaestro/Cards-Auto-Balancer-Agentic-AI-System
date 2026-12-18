"""Gradio UI for Card Battle Auto-Balancer.

This module provides a web interface for:
- Uploading card datasets (CSV)
- Configuring game game_config and balance goals
- Running the agentic balancing process
- Viewing results and downloading balanced cards
"""

import asyncio
import logging
import os
import tempfile
from collections.abc import AsyncGenerator, Generator
from typing import Any

import gradio as gr
from typing_extensions import TypedDict
import pandas as pd

from src import config
from src.orchestration import BalanceStateDict, Metrics
from src.database.config import async_session_factory, init_database
from src.models.card import Card
from src.models.game_state import BalanceGoals, GameConfig
from src.service.balancing_service import BalancingService, BalancingServiceError, SessionNotFoundError
from src.service.session_manager import SessionManager
from src.utils.csv_parser import load_cards_from_csv

# Global UI state for pause/resume functionality
_pause_requested = False  # Flag for pausing current session
_cancel_requested = False  # Flag for canceling current session
_session_state = "idle"  # Session state: idle/running/paused
_current_session_id: str | None = None  # Track current/last session ID
_global_service: BalancingService | None = None  # Singleton service with DB support
_global_session_manager: SessionManager | None = None  # Singleton session manager
_db_session = None  # Persistent database session


def _cleanup_asyncio_loop(loop: asyncio.AbstractEventLoop, timeout: float = 5.0) -> None:
    """Gracefully drain and close an asyncio event loop.

    Args:
        loop: Event loop to drain/close
        timeout: Maximum seconds to wait for pending tasks before cancelling
    """

    async def _drain(pending_timeout: float) -> None:
        current_task = asyncio.current_task()
        end_time = loop.time() + pending_timeout

        while True:
            pending = [
                task
                for task in asyncio.all_tasks()
                if task is not current_task and not task.done()
            ]
            if not pending:
                break

            remaining = end_time - loop.time()
            if remaining <= 0:
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                break

            wait_for = min(0.25, remaining)
            await asyncio.wait(pending, timeout=wait_for)

    try:
        loop.run_until_complete(_drain(timeout))
    except Exception as exc:  # pragma: no cover - best-effort cleanup
        logger.debug(f"Loop drain error: {exc}")

    try:
        loop.run_until_complete(loop.shutdown_asyncgens())
    except Exception as exc:  # pragma: no cover
        logger.debug(f"Error shutting down async generators: {exc}")

    try:
        loop.run_until_complete(asyncio.sleep(0))
    except Exception:
        pass

    try:
        loop.close()
    except Exception as exc:  # pragma: no cover
        logger.debug(f"Error closing loop: {exc}")


class StrategyPeriod(TypedDict):
    """Type definition for strategy timeline period."""

    Strategy: str
    Start: int
    Finish: float

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def init_service_with_database() -> BalancingService:
    """Initialize singleton BalancingService with database support for pause/resume.

    Returns:
        BalancingService instance with database persistence enabled

    Note:
        Creates persistent database session that lives for UI session lifetime.
        Required for pause/resume functionality.
    """
    global _global_service, _global_session_manager, _db_session

    if _global_service is None:
        await init_database()

        # Create persistent database session
        _db_session = async_session_factory()

        # Create singleton session manager
        if _global_session_manager is None:
            _global_session_manager = SessionManager()

        # Create service with database support
        _global_service = BalancingService(
            session_manager=_global_session_manager,
            results_cache={},
            db_session=_db_session
        )
        logger.info("✅ Initialized BalancingService with database support for pause/resume")

    return _global_service


async def get_paused_sessions() -> list[tuple[str, str]]:
    """Get list of paused sessions from database for resume dropdown.

    Returns:
        List of (session_id, display_label) tuples for Gradio dropdown

    Example:
        [("abc-123", "2024-01-15 14:30 | Iteration 5 | Fitness 0.72")]
    """
    try:
        # Ensure service is initialized
        service = await init_service_with_database()

        if not service.repository:
            return []

        # Query database for paused sessions
        from sqlalchemy import select
        from src.database.models import BalancingSession

        result = await service.repository.db.execute(
            select(BalancingSession)
            .where(BalancingSession.status == "paused")
            .order_by(BalancingSession.created_at.desc())
            .limit(20)  # Limit to 20 most recent
        )
        sessions = result.scalars().all()

        # Format for dropdown: (value, label)
        dropdown_items = []
        for session in sessions:
            created = session.created_at.strftime("%Y-%m-%d %H:%M")
            iteration = session.current_iteration or 0
            # Try to get fitness from session data
            fitness = "N/A"
            if hasattr(session, 'current_fitness') and session.current_fitness is not None:
                fitness = f"{session.current_fitness:.3f}"

            label = f"{created} | Iteration {iteration} | Fitness {fitness}"
            dropdown_items.append((session.id, label))

        logger.info(f"Found {len(dropdown_items)} paused sessions")
        return dropdown_items

    except Exception as e:
        logger.error(f"Failed to load paused sessions: {e}")
        return []


def request_pause() -> str:
    """Request pause of the current balancing run.

    Returns:
        Status message for UI
    """
    global _pause_requested
    _pause_requested = True
    logger.info("⏸️ Pause requested by user")
    return "⏸️ **Pause Requested** - Session will pause after current iteration completes..."


def request_cancel() -> str:
    """Request cancellation (destructive stop) of the current balancing run.

    Returns:
        Status message for UI
    """
    global _cancel_requested
    _cancel_requested = True
    logger.info("❌ Cancel requested by user")
    return "❌ **Cancel Requested** - Session will stop after current iteration (no save)..."


async def load_paused_sessions_list() -> dict[str, Any]:
    """Load list of paused sessions for dropdown (async wrapper for Gradio).

    Returns:
        Gradio update dict with dropdown choices
    """
    try:
        sessions = await get_paused_sessions()
        if not sessions:
            return gr.update(choices=[], value=None, info="No paused sessions found")

        # Extract just the labels for display (values are session IDs)
        choices = [(label, session_id) for session_id, label in sessions]
        return gr.update(
            choices=choices,
            value=None,
            info=f"Found {len(choices)} paused session(s) - Select one to resume"
        )
    except Exception as e:
        logger.error(f"Failed to load paused sessions: {e}")
        return gr.update(choices=[], value=None, info=f"Error loading sessions: {e}")


def check_api_key() -> bool:
    """Check if OpenAI API key is configured in environment.

    Returns:
        True if OPENAI_API_KEY exists in environment, False otherwise
    """
    api_key = os.environ.get("OPENAI_API_KEY")
    return api_key is not None and len(api_key) > 0


def load_cards_from_file(file: str | None) -> tuple[list[Card] | None, str]:
    """Load cards from uploaded CSV file.

    Args:
        file: File path string from Gradio upload (filepath mode)

    Returns:
        Tuple of (cards list or None, status message)
    """
    if file is None:
        return None, "⚠️ Please upload a CSV file"

    try:
        # Load cards from filepath (Gradio returns string when type="filepath")
        cards = load_cards_from_csv(file)

        # Minimum cards needed for adaptive deck building (from config)
        if len(cards) < config.MIN_CARD_POOL:
            return None, f"⚠️ Need at least {config.MIN_CARD_POOL} cards for deck building (found {len(cards)})"

        # Calculate deck size that will be used
        from src.simulation.deck_builder import calculate_deck_params
        deck_size, max_dups = calculate_deck_params(cards)

        status = (
            f"✅ Loaded {len(cards)} cards successfully\n\n"
            f"📦 Deck format: {deck_size}-card decks with max {max_dups} duplicates per card"
        )
        return cards, status

    except Exception as e:
        logger.error(f"Failed to load cards: {e}")
        return None, f"❌ Error loading cards: {e}"


def format_cards_table(cards: list[Card]) -> pd.DataFrame:
    """Format cards as a pandas DataFrame for display.

    Args:
        cards: List of Card objects

    Returns:
        DataFrame with card stats
    """
    data: list[object] = []
    for card in cards:
        data.append({
            "Name": card.name,
            "Cost": card.cost,
            "Type": card.card_type,
            "Damage": card.damage,
            "Armor": card.armor,
            "Healing": card.healing,
            "Effects": ", ".join(card.effects) if card.effects else "-",
        })

    return pd.DataFrame(data)


async def run_balancing_async(
    file: str | None,
    api_key: str,
    max_iterations: int,
    starting_hp: int,
    starting_mana: int,
    max_mana: int,
    mana_per_turn: int,
    target_winrate_min: int,
    target_winrate_max: int,
    target_duration_min: int,
    target_duration_max: int,
    progress: gr.Progress | None = None) -> AsyncGenerator[tuple[str, pd.DataFrame | None, str | None, str | None, object | None, object | None, object | None, object | None, str, object, object, object, object], None]:
    """Run the multi-agent balancing service with real-time streaming updates (async version).

    This async generator yields intermediate results after each iteration, allowing
    the UI to update in real-time as the multi-agent orchestrator progresses.

    The service includes automatic retry logic with exponential backoff
    (3 retries with 1s, 2s, 4s delays) for handling transient API failures.

    Args:
        file: Uploaded CSV file
        api_key: Optional OpenAI API key (from UI input)
        max_iterations: Maximum iterations
        starting_hp: Starting HP for players
        starting_mana: Starting mana
        max_mana: Maximum mana
        mana_per_turn: Mana gained per turn
        target_winrate_min: Minimum target win rate
        target_winrate_max: Maximum target win rate
        target_duration_min: Minimum target game duration
        target_duration_max: Maximum target game duration
        progress: Gradio progress tracker

    Yields:
        Tuple of (results_text, balanced_cards_df, download_csv_file, download_report_file,
                  fitness_chart, winrate_chart, strategy_timeline_chart, card_heatmap_chart,
                  reasoning_panel, csv_button_visibility, report_button_visibility,
                  balanced_table_visibility, reasoning_accordion_state)
        after each iteration. Final yield shows download buttons, table, and collapses accordion.
    """
    # Validate and set API key if provided
    if api_key and len(api_key.strip()) > 0:
        # Basic validation
        api_key = api_key.strip()
        if not api_key.startswith("sk-"):
            error_msg = "❌ **Invalid API Key Format:** OpenAI API keys must start with 'sk-'"
            # FIX: Use gr.update() to preserve charts from previous session
            # Gradio accepts gr.update() for all component types at runtime (type checker doesn't know this)
            yield error_msg, gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)  # pyright: ignore[reportReturnType]
            return

        # Temporarily set the API key in environment for this session
        os.environ["OPENAI_API_KEY"] = api_key
        logger.info("Using API key provided via UI (not stored permanently)")
    elif not check_api_key():
        # No key in UI and no key in env - fail early with helpful message
        error_msg = """❌ **Missing API Key:**
No OpenAI API key found. Please either:
1. Provide your API key in the input field above, OR
2. Configure `OPENAI_API_KEY` in your `.env` file

**To use .env file:**
- Create a `.env` file in the project root
- Add line: `OPENAI_API_KEY=sk-your-key-here`
- Restart the application

**Security Note:** Keys provided via UI are only used for this session and not stored."""
        # FIX: Use gr.update(None) to skip updating charts (preserves previous values)
        # This prevents clearing old charts when starting a new session
        # Gradio accepts gr.update() for all component types at runtime (type checker doesn't know this)
        yield error_msg, gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)  # pyright: ignore[reportReturnType]
        return
    # Load cards
    cards, status = load_cards_from_file(file)
    if cards is None:
        # FIX: Use gr.update() to skip updating charts (preserves previous values)
        # Gradio accepts gr.update() for all component types at runtime (type checker doesn't know this)
        yield status, gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)  # pyright: ignore[reportReturnType]
        return

    # Create game game_config
    game_config = GameConfig(
        starting_hp=starting_hp,
        starting_mana=starting_mana,
        max_mana=max_mana,
        mana_per_turn=mana_per_turn)

    # Create balance goals
    balance_goals = BalanceGoals(
        target_winrate_min=target_winrate_min / 100.0,  # Convert from percentage
        target_winrate_max=target_winrate_max / 100.0,
        target_turns_min=target_duration_min,
        target_turns_max=target_duration_max)

    # Reset pause and cancel flags at start of run
    global _pause_requested, _cancel_requested, _session_state, _current_session_id
    _pause_requested = False
    _cancel_requested = False
    _session_state = "running"

    # Create balancing service and run multi-agent orchestrator with streaming
    final_state: BalanceStateDict | None = None
    session_id: str | None = None
    service: BalancingService | None = None

    try:
        # Create service instance WITH database support for pause/resume
        service = await init_service_with_database()

        # Multi-agent orchestrator with streaming (includes automatic retry logic)
        logger.info(f"Starting multi-agent balancing orchestrator (max_iter={max_iterations})")
        if progress is not None:
            _ = progress(0, desc="🚀 Initializing multi-agent system...")

        # Start session
        session_id = await service.start_session(
            cards=cards,
            game_config=game_config,
            balance_goals=balance_goals,
            max_iterations=max_iterations
        )

        logger.info(f"Session created: {session_id}")

        # Create stream generator (store reference for proper cleanup)
        # Note: stream_updates now only needs session_id (data is cached in service)
        stream_gen = service.stream_updates(session_id=session_id)

        # Stream through iterations
        async for current_state in stream_gen:
            # Check for cancel request (destructive stop, no save)
            if _cancel_requested:
                logger.info("❌ Cancel requested - stopping session without saving")
                # Close stream generator properly
                if stream_gen:
                    try:
                        await stream_gen.aclose()
                        logger.debug("Stream generator closed after cancel request")
                    except Exception as close_err:
                        logger.debug(f"Error closing stream: {close_err}")

                # Cleanup session (don't save to DB)
                if session_id and service:
                    try:
                        await service.cleanup_session(session_id)
                        _session_state = "idle"
                        _current_session_id = None

                        cancel_msg = f"""## ❌ Session Canceled
**Session ID:** `{session_id}`
**Stopped at Iteration:** {current_state['iteration']}/{max_iterations}

Session was canceled and **not saved** to database.

You can start a new balancing session or resume a previously paused session."""

                        # Preserve charts when canceling
                        cancel_fitness_chart = create_metrics_chart(current_state)
                        cancel_winrate_chart = create_winrate_evolution_chart(current_state, int(target_winrate_min), int(target_winrate_max))
                        cancel_strategy_chart = create_strategy_timeline_chart(current_state)
                        cancel_heatmap_chart = create_card_modification_heatmap(current_state)
                        cancel_reasoning = format_reasoning_panel(current_state)

                        yield cancel_msg, None, None, None, cancel_fitness_chart, cancel_winrate_chart, cancel_strategy_chart, cancel_heatmap_chart, cancel_reasoning, gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=True)
                        return
                    except Exception as cancel_err:
                        logger.error(f"Failed to cancel session: {cancel_err}")
                        yield f"❌ **Failed to cancel session:** {cancel_err}", None, None, None, None, None, None, None, "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)
                        return

            # Check for pause request
            if _pause_requested:
                logger.info("⏸️ Pause requested - pausing session after current iteration")
                # Close stream generator properly
                if stream_gen:
                    try:
                        await stream_gen.aclose()
                        logger.debug("Stream generator closed after pause request")
                    except Exception as close_err:
                        logger.debug(f"Error closing stream: {close_err}")

                # Pause the session (saves to database)
                if session_id and service:
                    try:
                        await service.pause_session(session_id)
                        _session_state = "paused"
                        _current_session_id = session_id

                        iteration = current_state["iteration"]
                        fitness = current_state["fitness_score"]

                        pause_msg = f"""## ⏸️ Session Paused
**Session ID:** `{session_id}`
**Paused at Iteration:** {iteration}/{max_iterations}
**Current Fitness:** {fitness:.3f}/1.0

✅ **Session saved to database** - You can resume this session later.

**To Resume:**
1. Click "Refresh Session List" in the "Resume Previous Session" section above
2. Select your session from the dropdown
3. Click "Resume Session"

Your progress has been saved and you can safely close the browser."""

                        # FIX: Preserve charts when pausing (don't clear with None)
                        # Create charts from current state before pausing
                        pause_fitness_chart = create_metrics_chart(current_state)
                        pause_winrate_chart = create_winrate_evolution_chart(current_state, int(target_winrate_min), int(target_winrate_max))
                        pause_strategy_chart = create_strategy_timeline_chart(current_state)
                        pause_heatmap_chart = create_card_modification_heatmap(current_state)
                        pause_reasoning = format_reasoning_panel(current_state)

                        # Yield pause message with preserved charts (not None!)
                        yield pause_msg, None, None, None, pause_fitness_chart, pause_winrate_chart, pause_strategy_chart, pause_heatmap_chart, pause_reasoning, gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=True)
                        return
                    except Exception as pause_err:
                        logger.error(f"Failed to pause session: {pause_err}")
                        # Preserve charts even on error
                        error_fitness_chart = create_metrics_chart(current_state)
                        error_winrate_chart = create_winrate_evolution_chart(current_state, int(target_winrate_min), int(target_winrate_max))
                        error_strategy_chart = create_strategy_timeline_chart(current_state)
                        error_heatmap_chart = create_card_modification_heatmap(current_state)
                        error_reasoning = format_reasoning_panel(current_state)
                        yield f"❌ **Failed to pause session:** {pause_err}", None, None, None, error_fitness_chart, error_winrate_chart, error_strategy_chart, error_heatmap_chart, error_reasoning, gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=True)
                        return

            final_state = current_state
            iteration = current_state["iteration"]
            fitness = current_state["fitness_score"]

            # Update progress
            if progress is not None:
                progress_pct = (iteration / max_iterations) if max_iterations > 0 else 0
                _ = progress(progress_pct, desc=f"🔄 Iteration {iteration}/{max_iterations} | Fitness: {fitness:.3f}")

            # Format intermediate results
            intermediate_text = f"""## 🔄 Balancing in Progress...
**Agent Mode:** 🤖 Multi-Agent Orchestrator (5 Specialists)
**Current Iteration:** {iteration}/{max_iterations}
**Current Fitness:** {fitness:.3f}/1.0

*Multi-agent system analyzing and proposing changes... Updates appear below as they happen.*"""

            # Format intermediate reasoning (shows all iterations so far)
            intermediate_reasoning = format_reasoning_panel(current_state)

            # Create intermediate charts
            intermediate_fitness_chart = create_metrics_chart(current_state)
            intermediate_winrate_chart = create_winrate_evolution_chart(current_state, int(target_winrate_min), int(target_winrate_max))
            intermediate_strategy_chart = create_strategy_timeline_chart(current_state)
            intermediate_heatmap_chart = create_card_modification_heatmap(current_state)

            # Yield intermediate update (no download files yet, no final table yet, keep download buttons hidden, accordion stays open)
            yield intermediate_text, None, None, None, intermediate_fitness_chart, intermediate_winrate_chart, intermediate_strategy_chart, intermediate_heatmap_chart, intermediate_reasoning, gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=True)

    except (BalancingServiceError, SessionNotFoundError) as service_error:
        # Service error with user-friendly messaging
        error_msg = f"""❌ **AI Service Error**
{str(service_error)}

**Troubleshooting:**
- Check if `OPENAI_API_KEY` is set in `.env` file or provided in the UI
- Verify API key is valid and has credits
- Check your internet connection
- Check the application logs for more details"""

        logger.error(f"Balancing service failed: {service_error}")

        # Cleanup session if created
        if session_id and service is not None:
            try:
                await service.cleanup_session(session_id)
            except Exception:
                pass

        # FIX: Use gr.update() to preserve charts from previous session
        # Gradio accepts gr.update() for all component types at runtime (type checker doesn't know this)
        yield error_msg, gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)  # pyright: ignore[reportReturnType]
        return

    except Exception as error:
        # Unexpected error
        error_msg = f"""❌ **Unexpected Error**
An unexpected error occurred during balancing.

**Error:** {str(error)}

**Troubleshooting:**
- Check your card CSV file format
- Verify game game_config and balance goals are valid
- Check the application logs for more details"""

        logger.error(f"Unexpected error in balancing: {error}", exc_info=True)

        # Cleanup session if created
        if session_id and service is not None:
            try:
                await service.cleanup_session(session_id)
            except Exception:
                pass

        # FIX: Use gr.update() to preserve charts from previous session
        # Gradio accepts gr.update() for all component types at runtime (type checker doesn't know this)
        yield error_msg, gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)  # pyright: ignore[reportReturnType]
        return

    # At this point, final_state is guaranteed to be BalanceStateDict (all error paths returned)
    if final_state is None:
        # FIX: Use gr.update() to preserve charts from previous session
        # Gradio accepts gr.update() for all component types at runtime (type checker doesn't know this)
        yield "❌ **Error:** No final state available", gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)  # pyright: ignore[reportReturnType]
        return

    try:
        # Extract results - BalanceStateDict has all fields properly typed
        balanced_cards: list[Card] = final_state["current_cards"]
        fitness: float = final_state["fitness_score"]
        iterations: int = final_state["iteration"]
        metrics: Metrics | None = final_state["current_metrics"]

        # Handle None metrics (shouldn't happen but be defensive)
        if metrics is None:
            metrics = {"aggro_wr": 0.0, "control_wr": 0.0, "midrange_wr": 0.0, "avg_turns": 0.0}

        # Format results
        results_text = f"""## 🎯 Balancing Complete!
**Agent Mode:** 🤖 Multi-Agent Orchestrator (5 Specialists)
**Iterations:** {iterations}/{max_iterations}
**Final Fitness:** {fitness:.3f}/1.0

### Balance Metrics
- **Aggro Win Rate:** {metrics.get('aggro_wr', 0.0)*100:.1f}% (Target: {target_winrate_min}-{target_winrate_max}%)
- **Control Win Rate:** {metrics.get('control_wr', 0.0)*100:.1f}% (Target: {target_winrate_min}-{target_winrate_max}%)
- **Midrange Win Rate:** {metrics.get('midrange_wr', 0.0)*100:.1f}% (Target: {target_winrate_min}-{target_winrate_max}%)
- **Average Game Duration:** {metrics.get('avg_turns', 0.0):.1f} turns (Target: {target_duration_min}-{target_duration_max})

### Changes Made
"""

        # Show which cards were modified by comparing original vs balanced
        original_cards: list[Card] = final_state["original_cards"]
        original_dict = {card.name: card for card in original_cards}

        changes: list[str] = []
        for card in balanced_cards:
            original = original_dict.get(card.name)
            if original:
                # Check for any parameter changes
                changes_list = []
                if card.cost != original.cost:
                    changes_list.append(f"Cost {original.cost}→{card.cost}")
                if card.damage != original.damage:
                    changes_list.append(f"Damage {original.damage}→{card.damage}")
                if card.healing != original.healing:
                    changes_list.append(f"Healing {original.healing}→{card.healing}")
                if card.armor != original.armor:
                    changes_list.append(f"Armor {original.armor}→{card.armor}")

                if changes_list:
                    change_str = f"- **{card.name}**: {', '.join(changes_list)}"
                    changes.append(change_str)

        if changes:
            results_text += f"\n{len(changes)} cards modified:\n\n" + "\n".join(changes)
        else:
            results_text += "- No changes needed (cards already balanced)"

        # Create DataFrame
        balanced_df = format_cards_table(balanced_cards)

        # Export CSV using service
        csv_path = await service.export_csv(
            session_id=session_id,
            output_dir=tempfile.gettempdir()
        )

        # Export diagnostic report using service
        md_path = await service.export_diagnostic_report(
            session_id=session_id,
            output_dir=tempfile.gettempdir()
        )

        logger.info(f"Balancing complete: fitness={fitness:.3f}, iterations={iterations}")

        # Format reasoning panel
        reasoning_panel = format_reasoning_panel(final_state)

        # Create final charts
        final_fitness_chart = create_metrics_chart(final_state)
        final_winrate_chart = create_winrate_evolution_chart(final_state, int(target_winrate_min), int(target_winrate_max))
        final_strategy_chart = create_strategy_timeline_chart(final_state)
        final_heatmap_chart = create_card_modification_heatmap(final_state)

        # Final yield with all results including download files (CSV + MD report), show download buttons, show table, collapse accordion
        yield results_text, balanced_df, csv_path, md_path, final_fitness_chart, final_winrate_chart, final_strategy_chart, final_heatmap_chart, reasoning_panel, gr.update(visible=True), gr.update(visible=True), gr.update(visible=True), gr.update(open=False)

        # Cleanup session after successful completion
        if session_id:
            try:
                await service.cleanup_session(session_id)
                logger.info(f"Session cleaned up: {session_id}")
            except Exception as cleanup_error:
                logger.warning(f"Failed to cleanup session {session_id}: {cleanup_error}")

    except Exception as e:
        logger.error(f"Balancing failed: {e}", exc_info=True)
        error_msg = f"❌ **Error during balancing:**\n\n{str(e)}\n\nPlease check your API key if using multi-agent mode."

        # Cleanup session on error
        if session_id:
            try:
                await service.cleanup_session(session_id)
            except Exception:
                pass

        yield error_msg, None, None, None, None, None, None, None, "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)


def load_paused_sessions_sync() -> dict[str, Any]:
    """Synchronous wrapper for loading paused sessions (Gradio compatibility).

    Returns:
        Gradio update dict for dropdown
    """
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        result = loop.run_until_complete(load_paused_sessions_list())
        return result
    finally:
        loop.close()


async def run_resumed_balancing_async(
    session_id: str,
    target_winrate_min: float,
    target_winrate_max: float,
    max_iterations: int,
    progress: Any = None,
) -> AsyncGenerator[tuple[str, pd.DataFrame | None, str | None, str | None, object | None, object | None, object | None, object | None, str, object, object, object, object], None]:
    """Resume a paused balancing session and continue processing iterations.

    Args:
        session_id: Session ID to resume
        target_winrate_min: Target minimum win rate (for charts)
        target_winrate_max: Target maximum win rate (for charts)
        max_iterations: Maximum iterations (for progress display)
        progress: Gradio progress tracker (optional)

    Yields:
        Same tuple as run_balancing_async
    """
    global _pause_requested, _cancel_requested, _session_state, _current_session_id

    # Reset pause and cancel flags
    _pause_requested = False
    _cancel_requested = False
    _session_state = "running"
    _current_session_id = session_id

    final_state: BalanceStateDict | None = None
    service: BalancingService | None = None

    try:
        # Initialize service
        service = await init_service_with_database()

        # Resume the session (marks as running in DB)
        await service.resume_session(session_id)
        logger.info(f"Resumed session {session_id}, continuing iterations...")

        # Get current iteration for progress display
        status = await service.session_manager.get_session_status(session_id)
        current_iter = status.get("current_iteration", 0)

        if progress is not None:
            _ = progress(0, desc=f"▶️ Resuming from iteration {current_iter}...")

        # Create stream generator (continues from current iteration)
        stream_gen = service.stream_updates(session_id=session_id)

        # Stream through remaining iterations
        async for current_state in stream_gen:
            # Check for cancel request (destructive stop, no save)
            if _cancel_requested:
                logger.info("❌ Cancel requested - stopping session without saving")
                if stream_gen:
                    try:
                        await stream_gen.aclose()
                        logger.debug("Stream generator closed after cancel request")
                    except Exception as close_err:
                        logger.debug(f"Error closing stream: {close_err}")

                # Cleanup session (don't save to DB)
                if session_id and service:
                    try:
                        await service.cleanup_session(session_id)
                        _session_state = "idle"
                        _current_session_id = None

                        cancel_msg = f"""## ❌ Session Canceled
**Session ID:** `{session_id}`
**Stopped at Iteration:** {current_state['iteration']}/{max_iterations}

Session was canceled and **not saved** to database.

You can start a new balancing session or resume a previously paused session."""

                        # Preserve charts when canceling
                        cancel_fitness_chart = create_metrics_chart(current_state)
                        cancel_winrate_chart = create_winrate_evolution_chart(current_state, int(target_winrate_min), int(target_winrate_max))
                        cancel_strategy_chart = create_strategy_timeline_chart(current_state)
                        cancel_heatmap_chart = create_card_modification_heatmap(current_state)
                        cancel_reasoning = format_reasoning_panel(current_state)

                        yield cancel_msg, None, None, None, cancel_fitness_chart, cancel_winrate_chart, cancel_strategy_chart, cancel_heatmap_chart, cancel_reasoning, gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=True)
                        return
                    except Exception as cancel_err:
                        logger.error(f"Failed to cancel session: {cancel_err}")
                        yield f"❌ **Failed to cancel session:** {cancel_err}", None, None, None, None, None, None, None, "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)
                        return

            # Check for pause request
            if _pause_requested:
                logger.info("⏸️ Pause requested - pausing session after current iteration")
                if stream_gen:
                    try:
                        await stream_gen.aclose()
                        logger.debug("Stream generator closed after pause request")
                    except Exception as close_err:
                        logger.debug(f"Error closing stream: {close_err}")

                # Pause the session (saves to database)
                if session_id and service:
                    try:
                        await service.pause_session(session_id)
                        _session_state = "paused"
                        _current_session_id = session_id

                        iteration = current_state["iteration"]
                        fitness = current_state["fitness_score"]

                        pause_msg = f"""## ⏸️ Session Paused Again
**Session ID:** `{session_id}`
**Paused at Iteration:** {iteration}/{max_iterations}
**Current Fitness:** {fitness:.3f}/1.0

✅ **Session saved to database** - You can resume this session later.

**To Resume:** Click the "Resume" button again to continue."""

                        # Preserve charts when pausing
                        pause_fitness_chart = create_metrics_chart(current_state)
                        pause_winrate_chart = create_winrate_evolution_chart(current_state, int(target_winrate_min), int(target_winrate_max))
                        pause_strategy_chart = create_strategy_timeline_chart(current_state)
                        pause_heatmap_chart = create_card_modification_heatmap(current_state)
                        pause_reasoning = format_reasoning_panel(current_state)

                        yield pause_msg, None, None, None, pause_fitness_chart, pause_winrate_chart, pause_strategy_chart, pause_heatmap_chart, pause_reasoning, gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=True)
                        return
                    except Exception as pause_err:
                        logger.error(f"Failed to pause session: {pause_err}")
                        error_fitness_chart = create_metrics_chart(current_state)
                        error_winrate_chart = create_winrate_evolution_chart(current_state, int(target_winrate_min), int(target_winrate_max))
                        error_strategy_chart = create_strategy_timeline_chart(current_state)
                        error_heatmap_chart = create_card_modification_heatmap(current_state)
                        error_reasoning = format_reasoning_panel(current_state)
                        yield f"❌ **Failed to pause session:** {pause_err}", None, None, None, error_fitness_chart, error_winrate_chart, error_strategy_chart, error_heatmap_chart, error_reasoning, gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=True)
                        return

            final_state = current_state
            iteration = current_state["iteration"]
            fitness = current_state["fitness_score"]

            # Update progress
            if progress is not None:
                progress_pct = (iteration / max_iterations) if max_iterations > 0 else 0
                _ = progress(progress_pct, desc=f"🔄 Iteration {iteration}/{max_iterations} | Fitness: {fitness:.3f}")

            # Format intermediate results
            intermediate_text = f"""## 🔄 Balancing in Progress... (Resumed Session)
**Agent Mode:** 🤖 Multi-Agent Orchestrator (5 Specialists)
**Current Iteration:** {iteration}/{max_iterations}
**Current Fitness:** {fitness:.3f}/1.0

*Multi-agent system analyzing and proposing changes... Updates appear below as they happen.*"""

            # Format intermediate reasoning
            intermediate_reasoning = format_reasoning_panel(current_state)

            # Create intermediate charts
            intermediate_fitness_chart = create_metrics_chart(current_state)
            intermediate_winrate_chart = create_winrate_evolution_chart(current_state, int(target_winrate_min), int(target_winrate_max))
            intermediate_strategy_chart = create_strategy_timeline_chart(current_state)
            intermediate_heatmap_chart = create_card_modification_heatmap(current_state)

            # Yield intermediate update
            yield intermediate_text, None, None, None, intermediate_fitness_chart, intermediate_winrate_chart, intermediate_strategy_chart, intermediate_heatmap_chart, intermediate_reasoning, gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=True)

    except (BalancingServiceError, SessionNotFoundError) as service_error:
        error_msg = f"""❌ **Resume Failed**
{str(service_error)}

**Troubleshooting:**
- Check if the session still exists in the database
- Verify your API key is still valid
- Check the application logs for more details"""

        logger.error(f"Failed to resume session: {service_error}")

        if session_id and service is not None:
            try:
                await service.cleanup_session(session_id)
            except Exception:
                pass

        yield error_msg, gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)  # pyright: ignore[reportReturnType]
        return

    except Exception as error:
        error_msg = f"""❌ **Unexpected Error During Resume**
An unexpected error occurred while resuming the session.

**Error:** {str(error)}

**Troubleshooting:**
- Check the application logs for more details"""

        logger.error(f"Unexpected error resuming session: {error}", exc_info=True)

        if session_id and service is not None:
            try:
                await service.cleanup_session(session_id)
            except Exception:
                pass

        yield error_msg, gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)  # pyright: ignore[reportReturnType]
        return

    # Session completed successfully
    if final_state is None:
        yield "❌ **Error:** No final state available", gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)  # pyright: ignore[reportReturnType]
        return

    try:
        # Extract results
        balanced_cards: list[Card] = final_state["current_cards"]
        fitness: float = final_state["fitness_score"]
        iterations: int = final_state["iteration"]
        metrics: Metrics | None = final_state["current_metrics"]

        if metrics is None:
            metrics = {"aggro_wr": 0.0, "control_wr": 0.0, "midrange_wr": 0.0, "avg_turns": 0.0}

        # Format results
        results_text = f"""## 🎯 Resumed Session Complete!
**Agent Mode:** 🤖 Multi-Agent Orchestrator (5 Specialists)
**Iterations:** {iterations}/{max_iterations}
**Final Fitness:** {fitness:.3f}/1.0

### Balance Metrics
- **Aggro Win Rate:** {metrics.get('aggro_wr', 0.0)*100:.1f}% (Target: {target_winrate_min}-{target_winrate_max}%)
- **Control Win Rate:** {metrics.get('control_wr', 0.0)*100:.1f}% (Target: {target_winrate_min}-{target_winrate_max}%)
- **Midrange Win Rate:** {metrics.get('midrange_wr', 0.0)*100:.1f}% (Target: {target_winrate_min}-{target_winrate_max}%)
- **Average Game Duration:** {metrics.get('avg_turns', 0.0):.1f} turns

### Session Resumed Successfully ✅
This session was resumed from a paused state and completed successfully."""

        # Convert cards to DataFrame
        cards_data = [{"Name": c.name, "Cost": c.cost, "Damage": c.damage, "Healing": c.healing,
                      "Armor": c.armor, "Type": c.card_type, "Effects": "|".join(e.value for e in c.effects)}
                     for c in balanced_cards]
        df = pd.DataFrame(cards_data)

        # Create final charts
        final_fitness_chart = create_metrics_chart(final_state)
        final_winrate_chart = create_winrate_evolution_chart(final_state, int(target_winrate_min), int(target_winrate_max))
        final_strategy_chart = create_strategy_timeline_chart(final_state)
        final_heatmap_chart = create_card_modification_heatmap(final_state)
        final_reasoning = format_reasoning_panel(final_state)

        # Yield final results with download buttons visible
        yield results_text, df, None, None, final_fitness_chart, final_winrate_chart, final_strategy_chart, final_heatmap_chart, final_reasoning, gr.update(visible=True), gr.update(visible=True), df, gr.update(open=False)

    except Exception as e:
        logger.error(f"Error generating final results: {e}", exc_info=True)
        yield f"❌ **Error generating results:** {str(e)}", None, None, None, None, None, None, None, "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)


def run_resumed_balancing(
    target_winrate_min: float,
    target_winrate_max: float,
    max_iterations: int,
    progress: Any = None,
) -> Generator[tuple[str, pd.DataFrame | None, str | None, str | None, object | None, object | None, object | None, object | None, str, object, object, object, object], None, None]:
    """Synchronous wrapper for run_resumed_balancing_async (Gradio compatibility).

    Uses a background thread with its own event loop to avoid "Event loop is closed" errors
    that occur when httpx/OpenAI cleanup tasks are still running during loop teardown.

    Args:
        target_winrate_min: Target minimum win rate
        target_winrate_max: Target maximum win rate
        max_iterations: Maximum iterations
        progress: Gradio progress tracker (optional)

    Yields:
        Same as run_resumed_balancing_async
    """
    import queue
    import threading

    global _current_session_id

    if not _current_session_id:
        # Preserve charts when no session - don't clear them
        yield "❌ **No Session to Resume** - Click 'Start' to begin a new session.", gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)  # pyright: ignore[reportReturnType]
        return

    # Create queue for thread-safe communication
    result_queue: queue.Queue[tuple[str, Any]] = queue.Queue()

    # We've already validated _current_session_id is not None above
    session_id_to_resume = _current_session_id
    assert session_id_to_resume is not None  # Type narrowing

    def run_in_thread():
        """Run async generator in background thread with its own event loop.

        This allows the event loop to stay alive long enough for all httpx/OpenAI
        cleanup tasks to complete, avoiding "Event loop is closed" errors.
        """
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        async_gen = None

        try:
            async_gen = run_resumed_balancing_async(
                session_id_to_resume,
                target_winrate_min,
                target_winrate_max,
                max_iterations,
                progress
            )

            # Drive the async generator and send results to queue
            while True:
                try:
                    result = loop.run_until_complete(async_gen.__anext__())
                    result_queue.put(("result", result))
                except StopAsyncIteration:
                    result_queue.put(("done", None))
                    break
                except Exception as e:
                    logger.error(f"Error in resumed session: {e}", exc_info=True)
                    result_queue.put(("error", e))
                    break

        finally:
            if async_gen is not None:
                try:
                    loop.run_until_complete(async_gen.aclose())
                except Exception as e:
                    logger.debug(f"Error closing async generator: {e}")

            # Resumed sessions can leave multiple long-lived tasks (5 agents + simulations),
            # so give the loop longer to drain before forcing cancellation.
            _cleanup_asyncio_loop(loop, timeout=10.0)

    # Start background thread
    thread = threading.Thread(target=run_in_thread, daemon=True, name="ResumeBalancingThread")
    thread.start()
    logger.info("Started background thread for resume operation")

    # Yield results from queue (main thread)
    while True:
        try:
            # Each iteration takes ~20 seconds (LLM calls + simulations)
            # Allow up to 5 minutes for multiple iterations to complete
            msg_type, data = result_queue.get(timeout=300.0)

            if msg_type == "result":
                yield data
            elif msg_type == "done":
                logger.info("Resume operation completed successfully")
                break
            elif msg_type == "error":
                logger.error(f"Resume operation failed: {data}")
                # Preserve charts on error - don't clear them
                yield f"❌ **Resume Error:** {data}", gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)  # pyright: ignore[reportReturnType]
                break

        except queue.Empty:
            # Timeout - thread didn't produce results in 5 minutes
            logger.warning("Resume thread timeout - no results in 5 minutes")
            # Preserve charts on timeout - the background thread might still be working
            yield "❌ **Timeout** - Resume operation did not complete in 5 minutes. The background thread may still be processing. Check logs for details.", gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), gr.update(), "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)  # pyright: ignore[reportReturnType]
            break

    # Wait for background thread to finish cleanup (but don't block forever)
    thread.join(timeout=5.0)
    if thread.is_alive():
        logger.warning("Background thread still running after 5s - allowing it to finish in background")
    else:
        logger.debug("Background thread completed and cleaned up successfully")


def resume_session_sync(
    session_id: str | None,
) -> tuple[str, dict[str, Any]]:
    """Synchronous wrapper for resuming a session (Gradio compatibility).

    Args:
        session_id: Session ID to resume

    Returns:
        Tuple of (status_message, run_button_update)
    """
    if not session_id:
        return "⚠️ **No Session Selected** - Please select a session from the dropdown first.", gr.update()

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        # Initialize service
        service = loop.run_until_complete(init_service_with_database())

        # Resume the session
        loop.run_until_complete(service.resume_session(session_id))

        # Get session status to show details
        status = loop.run_until_complete(service.session_manager.get_session_status(session_id))
        iteration = status.get("current_iteration", 0)

        return (
            f"""✅ **Session Resumed Successfully!**

**Session ID:** `{session_id}`
**Resuming from Iteration:** {iteration}

The session will continue in the background. Check the Results panel on the right for progress updates.""",
            gr.update(visible=False)  # Hide run button since resume starts automatically
        )
    except SessionNotFoundError:
        return f"❌ **Session Not Found** - Session `{session_id}` does not exist in database.", gr.update()
    except BalancingServiceError as e:
        return f"❌ **Resume Failed** - {str(e)}", gr.update()
    except Exception as e:
        logger.error(f"Failed to resume session: {e}", exc_info=True)
        return f"❌ **Unexpected Error** - {str(e)}", gr.update()
    finally:
        loop.close()


def run_balancing(
    file: str | None,
    api_key: str,
    max_iterations: int,
    starting_hp: int,
    starting_mana: int,
    max_mana: int,
    mana_per_turn: int,
    target_winrate_min: int,
    target_winrate_max: int,
    target_duration_min: int,
    target_duration_max: int,
    progress: gr.Progress | None = None) -> Generator[tuple[str, pd.DataFrame | None, str | None, str | None, object | None, object | None, object | None, object | None, str, object, object, object, object], None, None]:
    """Synchronous wrapper for run_balancing_async() for Gradio compatibility.

    This function bridges the async service layer with Gradio's synchronous interface
    by creating an event loop and iterating through the async generator.

    Args:
        Same as run_balancing_async()

    Yields:
        Same as run_balancing_async()
    """
    # Create event loop for async operations
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    async_gen = None
    try:
        # Create async generator
        async_gen = run_balancing_async(
            file=file,
            api_key=api_key,
            max_iterations=max_iterations,
            starting_hp=starting_hp,
            starting_mana=starting_mana,
            max_mana=max_mana,
            mana_per_turn=mana_per_turn,
            target_winrate_min=target_winrate_min,
            target_winrate_max=target_winrate_max,
            target_duration_min=target_duration_min,
            target_duration_max=target_duration_max,
            progress=progress
        )

        # Iterate through async generator
        while True:
            try:
                # Get next item from async generator
                state = loop.run_until_complete(async_gen.__anext__())
                yield state
            except StopAsyncIteration:
                break
            except (ConnectionResetError, asyncio.exceptions.InvalidStateError, OSError) as e:
                # Windows-specific asyncio errors (WinError 995, etc.)
                # These occur when socket operations (OpenAI API calls) are interrupted
                # or when the event loop is in an invalid state
                logger.error(f"Network/asyncio error during iteration: {type(e).__name__}: {e}")
                # These errors indicate the event loop is in a bad state
                # We cannot safely continue, so break and report the error
                yield f"❌ **Network Error**\n\nA network error occurred during balancing.\n\n**Error:** {type(e).__name__}\n\nThis is usually a transient issue. Please try running the balancing again.", None, None, None, None, None, None, None, "", gr.update(visible=False), gr.update(visible=False), gr.update(visible=False), gr.update(open=False)
                break

    finally:
        # Clean up async generator if it exists
        if async_gen is not None:
            try:
                loop.run_until_complete(async_gen.aclose())
            except Exception as e:
                logger.debug(f"Error closing async generator: {e}")

        _cleanup_asyncio_loop(loop, timeout=5.0)


def lock_inputs() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Lock all input components during balancing and set buttons to running state.

    Returns:
        Tuple of gr.update() objects (dicts) for all input components (disabled state) + button states
    """
    global _session_state
    _session_state = "running"

    return (
        gr.update(interactive=False),  # file_upload
        gr.update(interactive=False),  # api_key_input
        gr.update(interactive=False),  # max_iterations
        gr.update(interactive=False),  # starting_hp
        gr.update(interactive=False),  # starting_mana
        gr.update(interactive=False),  # max_mana
        gr.update(interactive=False),  # mana_per_turn
        gr.update(interactive=False),  # target_winrate_min
        gr.update(interactive=False),  # target_winrate_max
        gr.update(interactive=False),  # target_duration_min
        gr.update(interactive=False),  # target_duration_max
        gr.update(visible=False),  # run_button
        gr.update(visible=False),  # resume_button
        gr.update(visible=True),   # cancel_button
        gr.update(visible=True),   # pause_button
        gr.update(value="🔄 Balancing in progress... UI inputs are locked."),  # lock_status
    )


def unlock_inputs() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Unlock all input components after balancing completes and reset buttons to idle state.

    Returns:
        Tuple of gr.update() objects (dicts) for all input components (enabled state) + button states
    """
    global _session_state
    _session_state = "idle"

    return (
        gr.update(interactive=True),   # file_upload
        gr.update(interactive=True),   # api_key_input
        gr.update(interactive=True),   # max_iterations
        gr.update(interactive=True),   # starting_hp
        gr.update(interactive=True),   # starting_mana
        gr.update(interactive=True),   # max_mana
        gr.update(interactive=True),   # mana_per_turn
        gr.update(interactive=True),   # target_winrate_min
        gr.update(interactive=True),   # target_winrate_max
        gr.update(interactive=True),   # target_duration_min
        gr.update(interactive=True),   # target_duration_max
        gr.update(visible=True),   # run_button
        gr.update(visible=True),   # resume_button
        gr.update(visible=False),  # cancel_button
        gr.update(visible=False),  # pause_button
        gr.update(value=""),  # lock_status (clear message)
    )


def format_reasoning_panel(state: BalanceStateDict) -> str:
    """Format agent reasoning data for display in the UI.

    Args:
        state: Final agent state with reasoning_log

    Returns:
        Formatted HTML/Markdown string with accordions for each iteration
    """
    reasoning_log = state.get("reasoning_log", [])
    if not reasoning_log:
        return "No iteration history available."

    # Build accordion-style display
    sections: list[str] = []
    for log_entry in reasoning_log:
        if not isinstance(log_entry, dict):
            continue

        iteration = log_entry.get("iteration", 0)
        fitness = log_entry.get("fitness_score", 0.0)
        selected_agent_name = log_entry.get("selected_agent_name", "Unknown Agent")

        # Find the selected agent's proposal to get reasoning and actions
        selected_agent_id = log_entry.get("selected_agent", "")
        selected_proposal = None

        all_proposals = log_entry.get("all_proposals", [])
        if isinstance(all_proposals, list):
            for proposal in all_proposals:
                if isinstance(proposal, dict) and proposal.get("agent_id") == selected_agent_id:
                    selected_proposal = proposal
                    break

        if selected_proposal is None:
            continue

        reasoning = selected_proposal.get("reasoning", "No reasoning provided")
        actions = selected_proposal.get("proposed_changes", [])

        # Format header
        header = f"### Iteration {iteration} | Fitness: {fitness:.3f} | Agent: {selected_agent_name}"

        # Format reasoning
        reasoning_section = f"**Agent Reasoning:**\n\n{reasoning}\n"

        # Format actions taken
        if isinstance(actions, list) and actions:
            actions_section = "\n**Actions Taken:**\n"
            for action in actions:
                if not isinstance(action, dict):
                    continue
                card = action.get("card", "Unknown")
                stat_type = action.get("type", "Unknown")
                old_val = action.get("old_value", "?")
                new_val = action.get("new_value", "?")
                actions_section += f"- `{card}` | {stat_type}: {old_val} → {new_val}\n"
        else:
            actions_section = "\n**Actions Taken:** No modifications\n"

        # Combine into section
        section = f"{header}\n\n{reasoning_section}{actions_section}\n---\n"
        sections.append(section)

    return "\n".join(sections)


def create_metrics_chart(state: BalanceStateDict) -> object | None:
    """Create a chart showing fitness progression over iterations.

    Args:
        state: Final agent state with reasoning_log

    Returns:
        Plotly figure or None
    """
    try:
        import plotly.graph_objects as go

        reasoning_log = state.get("reasoning_log", [])
        if not reasoning_log:
            return None

        # Extract iteration numbers and fitness scores
        iterations: list[int] = []
        fitness_scores: list[float] = []
        for entry in reasoning_log:
            if isinstance(entry, dict):
                iteration_val = entry.get("iteration", 0)
                fitness_val = entry.get("fitness_score", 0.0)
                if isinstance(iteration_val, int):
                    iterations.append(iteration_val)
                if isinstance(fitness_val, (int, float)):
                    fitness_scores.append(float(fitness_val))

        # Create line chart
        fig = go.Figure()
        _ = fig.add_trace(go.Scatter(
            x=iterations,
            y=fitness_scores,
            mode='lines+markers',
            name='Fitness Score',
            line=dict(color='#2ecc71', width=3),
            marker=dict(size=8),
        ))

        # Add target line
        _ = fig.add_hline(
            y=0.90,
            line_dash="dash",
            line_color="red",
            annotation_text="Convergence Threshold (0.90)",
        )

        _ = fig.update_layout(
            title="Fitness Score Progression",
            xaxis_title="Iteration",
            yaxis_title="Fitness Score (0.0-1.0)",
            yaxis=dict(range=[0, 1.0]),
            template="plotly_white",
            height=400,
        )

        return fig

    except ImportError:
        logger.warning("Plotly not available, skipping chart")
        return None
    except Exception as e:
        logger.error(f"Failed to create chart: {e}")
        return None


def create_winrate_evolution_chart(state: BalanceStateDict, target_min: int, target_max: int) -> object | None:
    """Create a multi-line chart showing win rate evolution for each archetype.

    Args:
        state: Final agent state with reasoning_log
        target_min: Target minimum win rate (percentage, e.g., 45)
        target_max: Target maximum win rate (percentage, e.g., 55)

    Returns:
        Plotly figure with archetype win rate trends or None
    """
    try:
        import plotly.graph_objects as go

        reasoning_log: list[dict[str, Any]] = state.get("reasoning_log", [])
        if not reasoning_log:
            return None

        # Extract iteration numbers
        iterations: list[int] = []
        aggro_winrates: list[float] = []
        control_winrates: list[float] = []
        midrange_winrates: list[float] = []

        for entry in reasoning_log:
            if not isinstance(entry, dict):
                continue

            iteration = entry.get("iteration", 0)
            iterations.append(iteration)

            # Extract metrics from selected agent's evaluation
            selected_metrics = entry.get("selected_metrics", {})

            # Convert from 0-1 to 0-100 percentage
            aggro_winrates.append(selected_metrics.get("aggro_wr", 0.0) * 100)
            control_winrates.append(selected_metrics.get("control_wr", 0.0) * 100)
            midrange_winrates.append(selected_metrics.get("midrange_wr", 0.0) * 100)

        # Create figure
        fig = go.Figure()

        # Add traces for each archetype with distinct colors
        _ = fig.add_trace(go.Scatter(
            x=iterations,
            y=aggro_winrates,
            mode='lines+markers',
            name='Aggro',
            line=dict(color='#e74c3c', width=2),  # Red
            marker=dict(size=6),
        ))

        _ = fig.add_trace(go.Scatter(
            x=iterations,
            y=control_winrates,
            mode='lines+markers',
            name='Control',
            line=dict(color='#3498db', width=2),  # Blue
            marker=dict(size=6),
        ))

        _ = fig.add_trace(go.Scatter(
            x=iterations,
            y=midrange_winrates,
            mode='lines+markers',
            name='Midrange',
            line=dict(color='#2ecc71', width=2),  # Green
            marker=dict(size=6),
        ))

        # Add target range as shaded area
        _ = fig.add_hrect(
            y0=target_min,
            y1=target_max,
            fillcolor="rgba(128, 128, 128, 0.2)",  # Light gray
            layer="below",
            line_width=0,
            annotation_text=f"Target Range ({target_min}-{target_max}%)",
            annotation_position="right",
        )

        # Update layout
        _ = fig.update_layout(
            title="Win Rate Evolution by Archetype",
            xaxis_title="Iteration",
            yaxis_title="Win Rate (%)",
            yaxis=dict(range=[0, 100]),
            template="plotly_white",
            height=400,
            legend=dict(
                orientation="h",
                yanchor="bottom",
                y=1.02,
                xanchor="right",
                x=1
            ),
        )

        return fig

    except ImportError:
        logger.warning("Plotly not available, skipping win rate chart")
        return None
    except Exception as e:
        logger.error(f"Failed to create win rate chart: {e}")
        return None


def create_strategy_timeline_chart(state: BalanceStateDict) -> object | None:
    """Create a timeline chart showing which agent was selected in each iteration.

    Args:
        state: Final agent state with reasoning_log

    Returns:
        Plotly figure with agent selection timeline or None
    """
    try:
        import plotly.graph_objects as go

        reasoning_log: list[dict[str, Any]] = state.get("reasoning_log", [])
        if not reasoning_log:
            return None

        # Extract agent selection periods (track when agent switches)
        agent_periods: list[dict[str, Any]] = []
        current_agent = reasoning_log[0].get("selected_agent", "unknown")
        current_agent_name = reasoning_log[0].get("selected_agent_name", "Unknown")
        start_iteration = reasoning_log[0].get("iteration", 1)

        for i, entry in enumerate(reasoning_log[1:], start=1):
            selected_agent = entry.get("selected_agent", "unknown")

            if selected_agent != current_agent or i == len(reasoning_log) - 1:
                # Agent changed or reached end
                end_iteration = reasoning_log[i - 1].get("iteration", i) if selected_agent != current_agent else entry.get("iteration", i + 1)

                agent_periods.append({
                    "Agent": current_agent_name,
                    "Start": start_iteration,
                    "Finish": end_iteration + 0.9,  # Add 0.9 to show full bar width
                })

                if selected_agent != current_agent:
                    current_agent = selected_agent
                    current_agent_name = entry.get("selected_agent_name", "Unknown")
                    start_iteration = entry.get("iteration", i + 1)

        # Handle last period if not added
        last_iteration = reasoning_log[-1].get("iteration", len(reasoning_log))
        if not agent_periods or agent_periods[-1]["Finish"] < last_iteration:
            agent_periods.append({
                "Agent": current_agent_name,
                "Start": start_iteration,
                "Finish": last_iteration + 0.9,
            })

        # Create timeline chart using Gantt-style bars
        fig = go.Figure()

        # Color mapping for different agents
        agent_colors = {
            "Cost Adjustment Agent": "#3498db",        # Blue
            "Stats Balancing Agent": "#e74c3c",        # Red
            "Archetype-Specific Agent": "#2ecc71",     # Green
            "Global Scaling Agent": "#f39c12",         # Orange
            "Effects Specialist Agent": "#9b59b6",     # Purple
        }

        # Add bars for each agent period
        for period in agent_periods:
            agent_name = period["Agent"]
            color = agent_colors.get(agent_name, "#95a5a6")  # Default gray

            _ = fig.add_trace(go.Bar(
                x=[period["Finish"] - period["Start"]],
                y=[agent_name],
                base=period["Start"],
                orientation='h',
                marker=dict(color=color),
                name=agent_name,
                showlegend=False,
                hovertemplate=f"<b>{agent_name}</b><br>Iterations: {period['Start']}-{int(period['Finish'])}<extra></extra>",
            ))

        # Update layout
        unique_agents = set(p["Agent"] for p in agent_periods)
        _ = fig.update_layout(
            title="Agent Selection Timeline",
            xaxis_title="Iteration",
            yaxis_title="Selected Agent",
            template="plotly_white",
            height=max(300, len(unique_agents) * 60),
            xaxis=dict(
                tickmode='linear',
                tick0=1,
                dtick=1,
            ),
            yaxis=dict(
                categoryorder='array',
                categoryarray=list(agent_colors.keys())  # Consistent ordering
            ),
        )

        return fig

    except ImportError:
        logger.warning("Plotly not available, skipping agent timeline chart")
        return None
    except Exception as e:
        logger.error(f"Failed to create agent timeline chart: {e}")
        return None


def create_card_modification_heatmap(state: BalanceStateDict) -> object | None:
    """Create a heatmap showing which cards were modified in each iteration.

    Args:
        state: Final agent state with reasoning_log

    Returns:
        Plotly figure with card modification heatmap or None
    """
    try:
        import plotly.graph_objects as go
        import numpy as np

        reasoning_log: list[dict[str, Any]] = state.get("reasoning_log", [])
        cards: list[Card] = state.get("current_cards", [])

        if not reasoning_log or not cards:
            return None

        # Get all card names
        card_names = [card.name for card in cards]
        iterations = [entry.get("iteration", 0) for entry in reasoning_log]

        # Create matrix: rows=cards, columns=iterations
        # Value: 1 if modified in that iteration, 0 otherwise
        modification_matrix = np.zeros((len(card_names), len(iterations)))

        # Track modifications from reasoning_log
        for iter_idx, entry in enumerate(reasoning_log):
            if not isinstance(entry, dict):
                continue

            # Find the selected agent's proposal
            selected_agent_id = entry.get("selected_agent")
            all_proposals = entry.get("all_proposals", [])

            # Find the selected proposal
            selected_proposal = None
            for proposal in all_proposals:
                if proposal.get("agent_id") == selected_agent_id:
                    selected_proposal = proposal
                    break

            if not selected_proposal:
                continue

            # Extract modifications from the selected proposal
            proposed_changes = selected_proposal.get("proposed_changes", [])
            for change in proposed_changes:
                card_name = change.get("card")
                if card_name and card_name in card_names:
                    card_idx = card_names.index(card_name)
                    modification_matrix[card_idx][iter_idx] = 1

        # Calculate total modifications per card
        total_mods = modification_matrix.sum(axis=1)

        # Sort cards by total modifications (most modified first)
        sorted_indices = np.argsort(-total_mods)
        sorted_card_names = [card_names[i] for i in sorted_indices]
        sorted_matrix = modification_matrix[sorted_indices]

        # Create heatmap
        fig = go.Figure(data=go.Heatmap(
            z=sorted_matrix,
            x=iterations,
            y=sorted_card_names,
            colorscale=[
                [0, '#f8f9fa'],      # White for no modification
                [1, '#e74c3c'],      # Red for modification
            ],
            showscale=False,
            hovertemplate='<b>%{y}</b><br>Iteration: %{x}<br>Modified: %{z}<extra></extra>',
        ))

        # Update layout
        _ = fig.update_layout(
            title="Card Modification Frequency Heatmap",
            xaxis_title="Iteration",
            yaxis_title="Card Name",
            template="plotly_white",
            height=max(400, len(card_names) * 25),
            xaxis=dict(
                dtick=1,
                side='top',
            ),
        )

        return fig

    except ImportError:
        logger.warning("Plotly/NumPy not available, skipping card modification heatmap")
        return None
    except Exception as e:
        logger.error(f"Failed to create card modification heatmap: {e}")
        return None


def create_ui() -> gr.Blocks:
    """Create and return the Gradio interface.

    Returns:
        Gradio Blocks interface
    """
    with gr.Blocks(title="Card Battle Auto-Balancer") as app:
        _ = gr.Markdown("""
            # 🎮 Card Battle Auto-Balancer
            ### Multi-Agent AI System using LangGraph & GPT-6 Luna

            Upload your card dataset, configure game game_config, and let the multi-agent system automatically balance your cards!

            **System Mode:** 🤖 **Multi-Agent Orchestrator** - 5 Specialized AI Agents working in parallel
            - **Cost Adjustment Agent** - Mana cost optimization
            - **Stats Balancing Agent** - Damage/healing/armor optimization
            - **Archetype Agent** - Aggro/Control/Midrange balance
            - **Global Scaling Agent** - System-wide adjustments
            - **Effects Specialist Agent** - Card effects optimization

            *Requires OpenAI API key in `.env` or input field below*
            """)

        # Resume Previous Session Section (NEW - Day 41 Pause/Resume Feature)
        with gr.Accordion("📂 Resume Previous Session", open=False):
            _ = gr.Markdown("""
                **Resume a paused balancing session from the database.**

                If you paused a balancing session previously, you can continue from where you left off.
                Click "Refresh Session List" to load available sessions.
                """)

            with gr.Row():
                refresh_sessions_button = gr.Button(
                    "🔄 Refresh Session List",
                    variant="secondary",
                    size="sm",
                )
                resume_session_button = gr.Button(
                    "▶️ Resume Session",
                    variant="primary",
                    size="sm",
                )

            session_dropdown = gr.Dropdown(
                label="Select Paused Session",
                choices=[],
                value=None,
                info="No paused sessions found - Click 'Refresh Session List' to load",
                interactive=True,
            )

            resume_status = gr.Markdown(
                value="",
                visible=True,
            )

        with gr.Row():
            with gr.Column(scale=1):
                _ = gr.Markdown("## 📤 Upload Cards")

                file_upload = gr.File(
                    label="Card Dataset (CSV)",
                    file_types=[".csv"],
                    type="filepath",
                )

                upload_status = gr.Markdown(
                    value="",
                    visible=True,
                )

                card_preview = gr.Dataframe(
                    label="Uploaded Cards Preview",
                    interactive=False,
                )

                # Preview uploaded cards
                def preview_cards(file: str | None) -> tuple[pd.DataFrame | None, str]:
                    cards, status = load_cards_from_file(file)
                    if cards:
                        return format_cards_table(cards), status
                    return None, status

                _ = file_upload.change(
                    fn=preview_cards,
                    inputs=[file_upload],
                    outputs=[card_preview, upload_status],
                )

                # Conditional API Key Input (only shown if not in .env)
                api_key_configured = check_api_key()

                api_key_input = gr.Textbox(
                    label="OpenAI API Key (optional if configured in .env)",
                    placeholder="sk-...",
                    type="password",
                    visible=not api_key_configured,
                    info="🔒 Key is only used for this session and not stored. For regular use, configure in .env file.",
                )

                if not api_key_configured:
                    _ = gr.Markdown("""
                        ⚠️ **Note:** No API key found in `.env` file.
                        You can provide one above, or configure `OPENAI_API_KEY` in your `.env` file for regular use.
                        """)

                _ = gr.Markdown("## ⚙️ Configuration")

                with gr.Accordion("Game Rules", open=True):
                    starting_hp = gr.Slider(
                        label="Starting HP",
                        minimum=config.STARTING_HP_MIN,
                        maximum=config.STARTING_HP_MAX,
                        value=config.DEFAULT_STARTING_HP,
                        step=config.STARTING_HP_STEP,
                    )
                    starting_mana = gr.Slider(
                        label="Starting Mana",
                        minimum=config.STARTING_MANA_MIN,
                        maximum=config.STARTING_MANA_MAX,
                        value=config.DEFAULT_STARTING_MANA,
                        step=config.STARTING_MANA_STEP,
                    )
                    max_mana = gr.Slider(
                        label="Maximum Mana",
                        minimum=config.MAX_MANA_MIN,
                        maximum=config.MAX_MANA_MAX,
                        value=config.DEFAULT_MAX_MANA,
                        step=config.MAX_MANA_STEP,
                    )
                    mana_per_turn = gr.Slider(
                        label="Mana Per Turn",
                        minimum=config.MANA_PER_TURN_MIN,
                        maximum=config.MANA_PER_TURN_MAX,
                        value=config.DEFAULT_MANA_PER_TURN,
                        step=config.MANA_PER_TURN_STEP,
                    )

                with gr.Accordion("Balance Goals", open=True):
                    with gr.Row():
                        target_winrate_min = gr.Slider(
                            label="Min Win Rate %",
                            minimum=config.WINRATE_SLIDER_MIN,
                            maximum=config.WINRATE_SLIDER_MAX,
                            value=config.DEFAULT_WINRATE_MIN,
                            step=config.WINRATE_STEP,
                        )
                        target_winrate_max = gr.Slider(
                            label="Max Win Rate %",
                            minimum=config.WINRATE_SLIDER_MIN_MAX,
                            maximum=config.WINRATE_SLIDER_MAX_MAX,
                            value=config.DEFAULT_WINRATE_MAX,
                            step=config.WINRATE_STEP,
                        )

                    with gr.Row():
                        target_duration_min = gr.Slider(
                            label="Min Game Duration (turns)",
                            minimum=config.TURNS_MIN_SLIDER_MIN,
                            maximum=config.TURNS_MIN_SLIDER_MAX,
                            value=config.DEFAULT_TURNS_MIN,
                            step=config.TURNS_STEP,
                        )
                        target_duration_max = gr.Slider(
                            label="Max Game Duration (turns)",
                            minimum=config.TURNS_MAX_SLIDER_MIN,
                            maximum=config.TURNS_MAX_SLIDER_MAX,
                            value=config.DEFAULT_TURNS_MAX,
                            step=config.TURNS_STEP,
                        )

                with gr.Accordion("Agent Settings", open=True):
                    max_iterations = gr.Slider(
                        label="Maximum Iterations",
                        minimum=config.ITERATIONS_MIN,
                        maximum=config.ITERATIONS_MAX,
                        value=config.ITERATIONS_DEFAULT,
                        step=1,
                        info=f"⚠️ Higher values = more LLM API calls = higher cost. Recommended: {config.ITERATIONS_DEFAULT} for most datasets.",
                    )

                lock_status = gr.Markdown(
                    value="",
                    visible=True,
                )

                with gr.Row():
                    run_button = gr.Button(
                        "🚀 Start",
                        variant="primary",
                        size="lg",
                        visible=True,
                    )
                    resume_button = gr.Button(
                        "▶️ Resume",
                        variant="primary",
                        size="lg",
                        visible=True,
                    )

                with gr.Row():
                    cancel_button = gr.Button(
                        "❌ Cancel",
                        variant="stop",
                        size="lg",
                        visible=False,
                    )
                    pause_button = gr.Button(
                        "⏸️ Pause",
                        variant="secondary",
                        size="lg",
                        visible=False,
                    )

            with gr.Column(scale=1):
                _ = gr.Markdown("## 📊 Results")

                results_text = gr.Markdown(
                    value="Results will appear here after balancing...",
                )

                # Charts in a row for side-by-side display
                with gr.Row():
                    fitness_chart = gr.Plot(
                        label="Fitness Progression",
                    )
                    winrate_chart = gr.Plot(
                        label="Win Rate Evolution",
                    )

                # New visualizations row
                with gr.Row():
                    strategy_timeline_chart = gr.Plot(
                        label="Strategy Timeline",
                    )
                    card_heatmap_chart = gr.Plot(
                        label="Card Modification Heatmap",
                    )

                # Agent Reasoning Panel
                reasoning_accordion = gr.Accordion("🧠 Agent Reasoning & Decision Making", open=True)
                with reasoning_accordion:
                    reasoning_panel = gr.Markdown(
                        value="Agent reasoning will appear here after balancing...",
                        elem_classes=["reasoning-panel"],
                    )

                balanced_cards_df = gr.Dataframe(
                    label="Balanced Cards",
                    interactive=False,
                    visible=False,
                )

                download_csv_button = gr.File(
                    label="📥 Download Balanced Cards (CSV)",
                    visible=False,
                )

                download_report_button = gr.File(
                    label="📄 Download Diagnostic Report (MD)",
                    visible=False,
                )

        # Define all components that need to be locked/unlocked
        lockable_components = [
            file_upload,
            api_key_input,
            max_iterations,
            starting_hp,
            starting_mana,
            max_mana,
            mana_per_turn,
            target_winrate_min,
            target_winrate_max,
            target_duration_min,
            target_duration_max,
            run_button,
            resume_button,
            cancel_button,
            pause_button,
            lock_status,
        ]

        # Connect the run button - lock inputs first, then run balancing
        _ = run_button.click(
            fn=lock_inputs,
            inputs=None,
            outputs=lockable_components,
        ).then(
            fn=run_balancing,
            inputs=[
                file_upload,
                api_key_input,
                max_iterations,
                starting_hp,
                starting_mana,
                max_mana,
                mana_per_turn,
                target_winrate_min,
                target_winrate_max,
                target_duration_min,
                target_duration_max,
            ],
            outputs=[results_text, balanced_cards_df, download_csv_button, download_report_button, fitness_chart, winrate_chart, strategy_timeline_chart, card_heatmap_chart, reasoning_panel, download_csv_button, download_report_button, balanced_cards_df, reasoning_accordion],
        ).then(
            fn=unlock_inputs,
            inputs=None,
            outputs=lockable_components,
        )

        # Connect pause button to request pause
        _ = pause_button.click(
            fn=request_pause,
            inputs=None,
            outputs=[lock_status],
        )

        # Connect cancel button to request cancel
        _ = cancel_button.click(
            fn=request_cancel,
            inputs=None,
            outputs=[lock_status],
        )

        # Connect resume button to resume last paused session
        # Works similar to Start button: lock → run → unlock
        _ = resume_button.click(
            fn=lock_inputs,
            inputs=None,
            outputs=lockable_components,
        ).then(
            fn=run_resumed_balancing,
            inputs=[
                target_winrate_min,
                target_winrate_max,
                max_iterations,
            ],
            outputs=[results_text, balanced_cards_df, download_csv_button, download_report_button, fitness_chart, winrate_chart, strategy_timeline_chart, card_heatmap_chart, reasoning_panel, download_csv_button, download_report_button, balanced_cards_df, reasoning_accordion],
        ).then(
            fn=unlock_inputs,
            inputs=None,
            outputs=lockable_components,
        )

        # Connect resume session buttons (NEW - Day 41 Pause/Resume)
        _ = refresh_sessions_button.click(
            fn=load_paused_sessions_sync,
            inputs=None,
            outputs=[session_dropdown],
        )

        _ = resume_session_button.click(
            fn=resume_session_sync,
            inputs=[session_dropdown],
            outputs=[resume_status, run_button],
        )

        _ = gr.Markdown("""
            ---
            ### 💡 Tips
            - **Multi-Agent System**: 5 specialized AI agents propose changes in parallel, orchestrator selects the best
            - **Pause/Resume**: ⏸️ Click "Pause" during balancing to save progress. Resume later from "Resume Previous Session" section
            - **Session Persistence**: All sessions are saved to database - you can close the browser and resume anytime
            - **Automatic Retry**: Built-in retry logic (3 attempts with exponential backoff) handles temporary API failures
            - **API Key**: Set `OPENAI_API_KEY` in `.env` file or provide in the UI input field above
            - **Iterations**: Start with 3-5 iterations for quick tests, increase for better convergence (10-20 recommended)
            - **Monitoring**: Check the fitness chart and reasoning panel to track multi-agent decisions
            - **Agent Reasoning**: Expand the reasoning accordion to see which agents were selected each iteration

            ### 📝 CSV Format
            Your CSV should have columns: `name,cost,damage,healing,armor,card_type,effects`

            Example:
            ```
            name,cost,damage,healing,armor,card_type,effects
            Fireball,3,6,0,0,spell,
            Knight,4,4,0,5,minion,taunt
            ```
            """)

    return app


def main() -> None:
    """Launch the Gradio UI."""
    app: gr.Blocks = create_ui()

    # Enable queue with extended timeout to prevent connection breaks during long LLM operations
    # Each iteration can take 30-60s (multiple API calls), so we need generous timeouts
    _ = app.queue(
        max_size=10,  # Max concurrent users
        default_concurrency_limit=1,  # Process one request at a time
    )

    # Add health check endpoint for Render.com monitoring
    # This endpoint responds instantly (non-blocking) even during heavy computation
    @app.app.get("/healthz")
    async def health_check() -> dict[str, str]:
        """Lightweight health check endpoint for container orchestration platforms.

        Returns:
            Simple JSON response indicating service is alive
        """
        return {"status": "healthy"}

    _ = app.launch(
        server_name="0.0.0.0",
        server_port=7860,
        share=False,
        max_threads=10,  # Allow multiple threads for better concurrency
    )


if __name__ == "__main__":
    main()
