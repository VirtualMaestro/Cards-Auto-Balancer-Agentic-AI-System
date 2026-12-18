"""Multi-Agent Orchestrator LangGraph workflow.

This module defines the multi-agent orchestrator's workflow graph,
which coordinates 5 specialized agents in parallel to propose, evaluate,
and apply the best card balancing changes.
"""

import copy
import logging
from collections.abc import AsyncGenerator
from typing import Any, Literal, cast

from langgraph.graph import END, StateGraph
from langgraph.graph.state import CompiledStateGraph

from src import config
from src.orchestration.llm_client import LLMError
from src.orchestration.orchestrator import BalancingOrchestrator
from src.orchestration.state import BalanceState, BalanceStateDict
from src.models.card import Card
from src.models.game_state import BalanceGoals, GameConfig

logger = logging.getLogger(__name__)


def _check_goals_status(state: BalanceState) -> tuple[bool, dict[str, bool | float]]:
    """Check if all balance goals are met.

    Single source of truth for goal checking to eliminate duplication.

    Args:
        state: Current balance state with metrics

    Returns:
        Tuple of (all_goals_met: bool, goal_details: dict)
        goal_details contains: aggro_ok, control_ok, midrange_ok, turns_ok,
                               aggro_wr, control_wr, midrange_wr, avg_turns
    """
    if state.current_metrics is None:
        return False, {}

    goals = state.balance_goals

    # Extract metrics
    aggro_wr = state.current_metrics.get("aggro_wr", 0.0)
    control_wr = state.current_metrics.get("control_wr", 0.0)
    midrange_wr = state.current_metrics.get("midrange_wr", 0.0)
    avg_turns = state.current_metrics.get("avg_turns", 0.0)

    # Check each goal
    aggro_ok = goals.target_winrate_min <= aggro_wr <= goals.target_winrate_max
    control_ok = goals.target_winrate_min <= control_wr <= goals.target_winrate_max
    midrange_ok = goals.target_winrate_min <= midrange_wr <= goals.target_winrate_max
    turns_ok = goals.target_turns_min <= avg_turns <= goals.target_turns_max

    all_goals_met = aggro_ok and control_ok and midrange_ok and turns_ok

    return all_goals_met, {
        "aggro_ok": aggro_ok,
        "control_ok": control_ok,
        "midrange_ok": midrange_ok,
        "turns_ok": turns_ok,
        "aggro_wr": aggro_wr,
        "control_wr": control_wr,
        "midrange_wr": midrange_wr,
        "avg_turns": avg_turns,
    }


def _generate_stopping_reason(
    state: BalanceState,
    reason_type: Literal["perfect", "plateau", "max_iterations"],
    goal_details: dict[str, bool | float],
    fitness_window: list[float] | None = None,
) -> str:
    """Generate detailed stopping reason message.

    Single source of truth for stopping reason generation.

    Args:
        state: Current balance state
        reason_type: Type of stopping condition
        goal_details: Dict with goal status (from _check_goals_status)
        fitness_window: Recent fitness scores (for plateau type only)

    Returns:
        Detailed stopping reason string
    """
    goals = state.balance_goals
    fitness = state.fitness_score

    if reason_type == "max_iterations":
        return (
            f"MAX_ITERATIONS_REACHED: Reached maximum iterations limit ({state.max_iterations}). "
            f"Final fitness: {fitness:.3f}"
        )

    # Extract metrics from goal_details
    aggro_wr = goal_details.get("aggro_wr", 0.0)
    control_wr = goal_details.get("control_wr", 0.0)
    midrange_wr = goal_details.get("midrange_wr", 0.0)
    avg_turns = goal_details.get("avg_turns", 0.0)

    if reason_type == "perfect":
        return (
            f"PERFECT_BALANCE_ACHIEVED: All balance goals met. "
            f"Aggro: {aggro_wr*100:.1f}% (target: {goals.target_winrate_min*100:.0f}-{goals.target_winrate_max*100:.0f}%), "
            f"Control: {control_wr*100:.1f}% (target: {goals.target_winrate_min*100:.0f}-{goals.target_winrate_max*100:.0f}%), "
            f"Midrange: {midrange_wr*100:.1f}% (target: {goals.target_winrate_min*100:.0f}-{goals.target_winrate_max*100:.0f}%), "
            f"Turns: {avg_turns:.1f} (target: {goals.target_turns_min}-{goals.target_turns_max}). "
            f"Final fitness: {fitness:.3f}"
        )

    # Plateau type
    window_values: list[float] = fitness_window or []
    fitness_variation = max(window_values) - min(window_values) if window_values else 0.0

    # Build lists of goals met/failed
    goals_met: list[str] = []
    goals_failed: list[str] = []

    aggro_ok = goal_details.get("aggro_ok", False)
    control_ok = goal_details.get("control_ok", False)
    midrange_ok = goal_details.get("midrange_ok", False)
    turns_ok = goal_details.get("turns_ok", False)

    if aggro_ok:
        goals_met.append(f"Aggro: {aggro_wr*100:.1f}% ✓")
    else:
        goals_failed.append(
            f"Aggro: {aggro_wr*100:.1f}% (target: {goals.target_winrate_min*100:.0f}-{goals.target_winrate_max*100:.0f}%) ✗"
        )

    if control_ok:
        goals_met.append(f"Control: {control_wr*100:.1f}% ✓")
    else:
        goals_failed.append(
            f"Control: {control_wr*100:.1f}% (target: {goals.target_winrate_min*100:.0f}-{goals.target_winrate_max*100:.0f}%) ✗"
        )

    if midrange_ok:
        goals_met.append(f"Midrange: {midrange_wr*100:.1f}% ✓")
    else:
        goals_failed.append(
            f"Midrange: {midrange_wr*100:.1f}% (target: {goals.target_winrate_min*100:.0f}-{goals.target_winrate_max*100:.0f}%) ✗"
        )

    if turns_ok:
        goals_met.append(f"Turns: {avg_turns:.1f} ✓")
    else:
        goals_failed.append(
            f"Turns: {avg_turns:.1f} (target: {goals.target_turns_min}-{goals.target_turns_max}) ✗"
        )

    iteration_progress = state.iteration / state.max_iterations if state.max_iterations > 0 else 0.0
    all_goals_met = aggro_ok and control_ok and midrange_ok and turns_ok

    stopping_reason = (
        f"FITNESS_PLATEAU_DETECTED: Fitness scores stabilized (variation: {fitness_variation:.4f} < {config.PLATEAU_FITNESS_VARIATION_THRESHOLD:.2f} threshold) "
        f"over last {config.PLATEAU_WINDOW_SIZE} iterations: {fitness_window}. Final fitness: {fitness:.3f}. "
        f"\n  Goals Met ({len(goals_met)}/4): {', '.join(goals_met) if goals_met else 'None'}. "
        f"\n  Goals Failed ({len(goals_failed)}/4): {', '.join(goals_failed) if goals_failed else 'None'}. "
        f"\n  Iteration progress: {state.iteration}/{state.max_iterations} ({iteration_progress*100:.1f}%). "
        f"\n  Note: System stopped due to fitness plateau. "
    )

    if all_goals_met:
        stopping_reason += "All goals were met at convergence."
    else:
        stopping_reason += f"Goals not fully met, but plateau detected after {state.iteration} iterations."

    return stopping_reason


async def orchestrate_node(state: BalanceState) -> dict[str, Any]:
    """Run multi-agent orchestrator to propose, evaluate, and select best changes.

    This node:
    1. Runs all 5 specialized agents in parallel to generate proposals
    2. Evaluates each proposal through simulation (in parallel)
    3. Selects the best proposal based on actual fitness
    4. Updates state with the winning proposal

    Args:
        state: Current balance state

    Returns:
        Dictionary with updated state fields
    """
    logger.info(f"Orchestrate node: Running multi-agent orchestration for iteration {state.iteration}")

    # Create orchestrator instance
    orchestrator = BalancingOrchestrator()

    try:
        updated_state = await orchestrator.balance_iteration(state)
    except LLMError:
        raise  # LLM unavailable: stop the run instead of counting empty iterations
    except Exception as exc:  # pragma: no cover - defensive fallback
        logger.error(f"Orchestration failed: {exc}", exc_info=True)
        return {"iteration": state.iteration + 1}
    finally:
        await orchestrator.aclose()

    logger.info(
        f"Orchestration complete: iteration {updated_state.iteration}, "
        f"fitness {updated_state.fitness_score:.3f}"
    )

    # Check stopping conditions using helper functions
    converged = False
    stopping_reason = ""

    # Check perfect balance (all goals met)
    all_goals_met, goal_details = _check_goals_status(updated_state)

    if all_goals_met:
        converged = True
        stopping_reason = _generate_stopping_reason(updated_state, "perfect", goal_details)
        logger.info("Convergence: Perfect balance achieved!")
    # Check fitness plateau
    elif hasattr(updated_state, "best_fitness_window") and len(updated_state.best_fitness_window) >= config.PLATEAU_WINDOW_SIZE:
        window = updated_state.best_fitness_window[-config.PLATEAU_WINDOW_SIZE:]
        fitness_variation = max(window) - min(window)

        if fitness_variation < config.PLATEAU_FITNESS_VARIATION_THRESHOLD:
            # Only generate stopping_reason if we would actually stop
            min_iterations_before_plateau = 10
            should_stop = all_goals_met and (updated_state.iteration + 1) >= min_iterations_before_plateau

            if should_stop:
                stopping_reason = _generate_stopping_reason(
                    updated_state,
                    "plateau",
                    goal_details,
                    fitness_window=window
                )

    # Check max iterations
    if updated_state.iteration + 1 >= state.max_iterations:
        stopping_reason = _generate_stopping_reason(updated_state, "max_iterations", goal_details)

    # Return updated fields
    # CRITICAL: Must include best_checkpoint_* fields for checkpoint restoration to work!
    return {
        "current_cards": updated_state.current_cards,
        "fitness_score": updated_state.fitness_score,
        "current_metrics": updated_state.current_metrics,
        "iteration": updated_state.iteration + 1,  # Increment for next iteration
        "history": updated_state.history,
        "selected_agent_history": updated_state.selected_agent_history,
        "reasoning_log": updated_state.reasoning_log,
        "best_checkpoint_fitness": updated_state.best_checkpoint_fitness,
        "best_checkpoint_cards": updated_state.best_checkpoint_cards,
        "best_fitness_window": updated_state.best_fitness_window,
        "converged": converged,  # Set converged flag for report generation
        "stopping_reason": stopping_reason,  # Detailed explanation of why stopping
    }


def routing_node(state: BalanceState) -> Literal["orchestrate", "END"]:
    """Decide whether to continue iterating or finish.

    Routing logic (priority order):
    1. Max iterations - User's hard limit (stop)
    2. Perfect balance - All balance goals met (stop, saves tokens)
    3. Plateau - Fitness stable AND goals met AND min iterations (stop, no progress)
    4. Otherwise - Continue iterating

    Args:
        state: Current balance state

    Returns:
        "orchestrate" to continue, "END" to finish
    """
    # 1. Check iteration limit (user control)
    if state.iteration >= state.max_iterations:
        all_goals_met, goal_details = _check_goals_status(state)
        stopping_reason = _generate_stopping_reason(state, "max_iterations", goal_details)
        logger.info(f"Routing: END (reached max iterations {state.max_iterations})")
        logger.warning(stopping_reason)
        return "END"

    # 2. Check perfect balance (all balance goals met - saves tokens)
    all_goals_met, goal_details = _check_goals_status(state)

    if all_goals_met:
        stopping_reason = _generate_stopping_reason(state, "perfect", goal_details)
        aggro_wr = goal_details.get("aggro_wr", 0.0)
        control_wr = goal_details.get("control_wr", 0.0)
        midrange_wr = goal_details.get("midrange_wr", 0.0)
        avg_turns = goal_details.get("avg_turns", 0.0)

        logger.info(
            f"Routing: END (all balance goals achieved! "
            f"Aggro: {aggro_wr*100:.1f}%, Control: {control_wr*100:.1f}%, "
            f"Midrange: {midrange_wr*100:.1f}%, Turns: {avg_turns:.1f})"
        )
        logger.info(stopping_reason)
        return "END"

    # 3. Check plateau (only stop if goals met AND minimum iterations completed)
    if hasattr(state, "best_fitness_window") and len(state.best_fitness_window) >= config.PLATEAU_WINDOW_SIZE:
        window = state.best_fitness_window[-config.PLATEAU_WINDOW_SIZE:]
        fitness_variation = max(window) - min(window)

        logger.debug(
            f"Plateau check: window={[f'{f:.3f}' for f in window]}, "
            f"variation={fitness_variation:.4f}, threshold={config.PLATEAU_FITNESS_VARIATION_THRESHOLD:.2f}"
        )

        if fitness_variation < config.PLATEAU_FITNESS_VARIATION_THRESHOLD:
            MIN_ITERATIONS_BEFORE_PLATEAU = 10
            iteration_progress = state.iteration / state.max_iterations

            # Stop on plateau ONLY if goals are met AND we've done at least 10 iterations
            # CRITICAL FIX: Removed 80% iteration threshold that was stopping prematurely
            # Old logic allowed stopping at 40/50 iterations even when goals NOT met
            # (even when Aggro 64.2%, Control 39.3% - both outside target range)
            should_stop = all_goals_met and state.iteration >= MIN_ITERATIONS_BEFORE_PLATEAU

            # Log detailed plateau decision
            aggro_wr = goal_details.get("aggro_wr", 0.0)
            control_wr = goal_details.get("control_wr", 0.0)
            midrange_wr = goal_details.get("midrange_wr", 0.0)
            logger.info(
                f"Plateau detected! Goals met: {all_goals_met}, "
                f"Iteration: {state.iteration}/{state.max_iterations} ({iteration_progress*100:.1f}%), "
                f"Threshold: {config.PLATEAU_ITERATION_THRESHOLD*100:.0f}%, "
                f"Min required: {MIN_ITERATIONS_BEFORE_PLATEAU}, "
                f"Will stop: {should_stop}"
            )
            logger.debug(
                f"Current metrics: Aggro={aggro_wr*100:.1f}%, "
                f"Control={control_wr*100:.1f}%, Midrange={midrange_wr*100:.1f}%"
            )

            if should_stop:
                stopping_reason = _generate_stopping_reason(state, "plateau", goal_details, fitness_window=window)
                logger.info(f"Routing: END (converged, fitness stable at {state.fitness_score:.3f})")
                logger.warning(stopping_reason)
                return "END"
            else:
                # Plateau detected but continuing (goals not met or not enough iterations yet)
                iterations_remaining = state.max_iterations - state.iteration
                logger.warning(
                    f"Fitness plateau detected (variation: {fitness_variation:.4f}), but continuing because "
                    f"goals not met (all_goals_met={all_goals_met}). "
                    f"Progress: {iteration_progress*100:.1f}% ({state.iteration}/{state.max_iterations}), "
                    f"{iterations_remaining} iterations remaining"
                )

    # 4. Otherwise, continue iterating
    logger.info(f"Routing: orchestrate (iteration {state.iteration}/{state.max_iterations}, fitness {state.fitness_score:.3f})")
    return "orchestrate"


def create_multiagent_orchestrator() -> CompiledStateGraph:
    """Create and compile the multi-agent orchestrator workflow.

    This workflow coordinates 5 specialized agents:
    1. CostAdjustmentAgent - Mana cost optimization
    2. StatsBalancingAgent - Damage/healing/armor balance
    3. ArchetypeSpecificAgent - Aggro/control/midrange balance
    4. GlobalScalingAgent - System-wide proportional adjustments
    5. EffectsSpecialistAgent - Card effects optimization

    The workflow follows this structure:
    1. Initialize → Set up state, backup cards
    2. Orchestrate → Run all agents, evaluate proposals, select best
    3. Routing → Decide whether to continue or finish
       - orchestrate → back to Orchestrate
       - END → Finish

    Returns:
        Compiled LangGraph workflow
    """
    # Create state graph
    workflow = StateGraph(BalanceState)

    # Add nodes
    _ = workflow.add_node("initialize", _initialize_node)
    _ = workflow.add_node("orchestrate", orchestrate_node)

    # Set entry point
    _ = workflow.set_entry_point("initialize")

    # Add edge from initialize to orchestrate
    _ = workflow.add_edge("initialize", "orchestrate")

    # Add conditional routing from orchestrate
    _ = workflow.add_conditional_edges(
        "orchestrate",
        routing_node,
        {
            "orchestrate": "orchestrate",  # Continue iterating
            "END": END,  # Finish
        },
    )

    # Compile graph
    return workflow.compile()


def run_multiagent_orchestrator(
    cards: list[Card],
    game_config: GameConfig,
    balance_goals: BalanceGoals,
    max_iterations: int = 20,
) -> BalanceStateDict:
    """Is not in use in the production code. Only for testing.
    Run the multi-agent orchestrator on a set of cards.

    Args:
        cards: List of Card objects to balance
        game_config: GameRules configuration
        balance_goals: BalanceGoals to optimize for
        max_iterations: Maximum iterations (safety limit)

    Returns:
        Final state after balancing (as dictionary with typed fields)
    """
    # Create initial state
    initial_state = BalanceState(
        current_cards=cards,
        original_cards=copy.deepcopy(cards),  # Backup
        game_config=game_config,
        balance_goals=balance_goals,
        iteration=0,
        max_iterations=max_iterations,
        current_metrics=None,
        fitness_score=0.0,
        history=[],
        agent_strategy="MULTI_AGENT",  # Indicate multi-agent mode
        next_action="",
        stuck_counter=0,
        converged=False,
        best_fitness_window=[],
        best_checkpoint_fitness=0.0,
        best_checkpoint_cards=None,
    )

    # Create and run orchestrator
    orchestrator = create_multiagent_orchestrator()

    # Use high static recursion_limit from config (safety net for infinite loops)
    # The orchestrator's own stopping conditions (max_iterations, convergence) control actual iteration count
    # LangGraph's invoke() returns generic dict, cast to our typed structure
    # NOTE: orchestrate_node is async, so we must use ainvoke() wrapped in asyncio.run()
    import asyncio

    final_state = cast(
        BalanceStateDict,
        asyncio.run(
            orchestrator.ainvoke(initial_state, {"recursion_limit": config.RECURSION_LIMIT})
        ),
    )

    # Use best checkpoint if it has better fitness than final state
    best_checkpoint_fitness = final_state.get("best_checkpoint_fitness", 0.0)
    final_fitness = final_state.get("fitness_score", 0.0)
    best_checkpoint_cards = final_state.get("best_checkpoint_cards")

    if (
        best_checkpoint_fitness > final_fitness
        and best_checkpoint_cards is not None
    ):
        logger.info(
            f"Using best checkpoint (fitness {best_checkpoint_fitness:.3f}) "
            f"instead of final state (fitness {final_fitness:.3f})"
        )
        # Restore best checkpoint cards
        final_state["current_cards"] = best_checkpoint_cards
        final_state["fitness_score"] = best_checkpoint_fitness

        # Update stopping_reason to reflect checkpoint restoration
        stopping_reason = final_state.get("stopping_reason", "")
        if stopping_reason:
            # Replace the fitness value in stopping reason with checkpoint fitness
            import re
            stopping_reason = re.sub(
                r"Final fitness: \d+\.\d+",
                f"Final fitness: {best_checkpoint_fitness:.3f} (restored from best checkpoint)",
                stopping_reason
            )
            final_state["stopping_reason"] = stopping_reason

    return final_state


async def run_multiagent_orchestrator_streaming(
    cards: list[Card],
    game_config: GameConfig,
    balance_goals: BalanceGoals,
    max_iterations: int,
    initial_state: BalanceState | None = None,
) -> AsyncGenerator[BalanceStateDict, None]:
    """Run the multi-agent orchestrator with streaming updates after each iteration.

    This function yields intermediate states, allowing UI to update in real-time
    as the orchestrator progresses through iterations.

    Args:
        cards: List of Card objects to balance
        game_config: GameRules configuration
        balance_goals: BalanceGoals to optimize for
        max_iterations: Maximum iterations (safety limit)
        initial_state: Optional initial state to resume from (Day 41).
                      If provided, orchestrator continues from this state.
                      If None, creates new state from scratch.

    Yields:
        BalanceStateDict after each orchestration (iteration complete)
        Final state is the last yield

    Example:
        >>> # Start new session
        >>> async for state in run_multiagent_orchestrator_streaming(cards, game_config, goals):
        >>>     print(f"Iteration {state['iteration']}, Fitness: {state['fitness_score']}")
        >>>
        >>> # Resume from saved state (Day 41)
        >>> async for state in run_multiagent_orchestrator_streaming(
        >>>     cards, game_config, goals, max_iterations=20, initial_state=resumed_state
        >>> ):
        >>>     print(f"Resumed at iteration {state['iteration']}")

    Note:
        When resuming (initial_state provided), simulations use new random seeds.
        This is acceptable for Monte Carlo methods - variance helps exploration.
    """
    # Use provided state or create new one (Day 41 - resume support)
    if initial_state is not None:
        # Resume from provided state
        logger.info(
            f"Resuming orchestrator from iteration {initial_state.iteration} "
            f"(fitness: {initial_state.fitness_score:.3f})"
        )
        state = initial_state
    else:
        # Create initial state for new session
        state = BalanceState(
            current_cards=cards,
            original_cards=copy.deepcopy(cards),  # Backup
            game_config=game_config,
            balance_goals=balance_goals,
            iteration=0,
            max_iterations=max_iterations,
            current_metrics=None,
            fitness_score=0.0,
            history=[],
            agent_strategy="MULTI_AGENT",  # Indicate multi-agent mode
            next_action="",
            stuck_counter=0,
            converged=False,
            best_fitness_window=[],
            best_checkpoint_fitness=0.0,
            best_checkpoint_cards=None,
        )

    # Create orchestrator
    orchestrator = create_multiagent_orchestrator()

    # Stream through the graph
    # LangGraph's stream() yields full state snapshots with stream_mode="values"
    last_iteration = -1
    current_iteration = -1  # Initialize to handle case where loop doesn't execute
    typed_state: BalanceStateDict | None = (
        None  # Initialize to handle case where loop doesn't execute
    )

    try:
        async for current_state in orchestrator.astream(
            state, {"recursion_limit": config.RECURSION_LIMIT}, stream_mode="values"
        ):
            # current_state is the full accumulated state (BalanceStateDict)
            typed_state = cast(BalanceStateDict, current_state)
            current_iteration = typed_state.get("iteration", 0)

            # Yield when iteration changes (after orchestration complete)
            if current_iteration > last_iteration and current_iteration > 0:
                last_iteration = current_iteration
                logger.info(
                    f"Streaming update: iteration {current_iteration}, "
                    f"fitness {typed_state.get('fitness_score', 0):.3f}"
                )
                yield typed_state

    except Exception as e:
        # Log streaming errors but don't crash - yield error state
        logger.error(f"Error during orchestrator streaming: {e}", exc_info=True)
        if typed_state is not None:
            # Yield last known good state
            yield typed_state
        raise  # Re-raise to be handled by caller

    # Always yield the final state (even if iteration didn't change)
    # This ensures UI gets the final complete result
    if typed_state is not None and current_iteration >= 0:
        # Use best checkpoint if it has better fitness than final state
        best_checkpoint_fitness = typed_state.get("best_checkpoint_fitness", 0.0)
        final_fitness = typed_state.get("fitness_score", 0.0)
        best_checkpoint_cards = typed_state.get("best_checkpoint_cards")

        if (
            best_checkpoint_fitness > final_fitness
            and best_checkpoint_cards is not None
        ):
            logger.info(
                f"Using best checkpoint (fitness {best_checkpoint_fitness:.3f}) "
                f"instead of final state (fitness {final_fitness:.3f})"
            )
            # Restore best checkpoint cards
            typed_state["current_cards"] = best_checkpoint_cards
            typed_state["fitness_score"] = best_checkpoint_fitness

            # Update stopping_reason to reflect checkpoint restoration
            stopping_reason = typed_state.get("stopping_reason", "")
            if stopping_reason:
                # Replace the fitness value in stopping reason with checkpoint fitness
                import re
                stopping_reason = re.sub(
                    r"Final fitness: \d+\.\d+",
                    f"Final fitness: {best_checkpoint_fitness:.3f} (restored from best checkpoint)",
                    stopping_reason
                )
                typed_state["stopping_reason"] = stopping_reason

        yield typed_state


def _initialize_node(state: BalanceState) -> dict[str, object]:
    """Initialize the balancing process.

    Sets up the initial state by:
    - Backing up original card parameters
    - Setting iteration counter to 0
    - Initializing agent strategy
    - Initializing progressive boundary fields
    - Detecting outlier cards requiring custom boundaries

    Args:
        state: Current balance state

    Returns:
        Updated state dict with all required fields for LangGraph propagation

    Note:
        If state.iteration > 0, this is a resumed session - skip initialization
        to preserve the restored state from the database.
    """
    # FIX: Skip initialization for resumed sessions (Day 41 pause/resume)
    # When resuming from database, state.iteration > 0, so don't reset it
    if state.iteration > 0:
        logger.info(
            f"Skipping initialization - resuming from iteration {state.iteration}"
        )
        # Return empty dict to preserve all existing state fields
        return {}

    # This is a new session - perform full initialization
    logger.info("Initializing new balancing session")

    # Backup original card values
    for card in state.current_cards:
        card.backup_original_values()

    # Detect outlier cards that need custom boundaries
    # This runs once at initialization to identify extreme cards like QuickStrike
    outlier_boundaries = _detect_outlier_cards(state.current_cards)

    # Initialize state
    # IMPORTANT: All fields must be returned for LangGraph to propagate them
    # LangGraph uses partial state updates - only returned fields are kept
    return {
        "iteration": 0,
        "agent_strategy": "analyze_winrates",  # Default starting strategy
        "next_action": "",
        "stuck_counter": 0,
        "converged": False,
        # Progressive boundaries fields (CRITICAL for state propagation)
        "current_min_ratio": 0.50,  # Start conservative (50% of original)
        "current_max_ratio": config.DEFAULT_MAX_RATIO,  # Maximum stat ratio (constant, from config)
        "iterations_since_last_modification": 0,  # Stuckness counter
        "boundary_change_history": [],  # Audit trail of boundary changes
        "outlier_boundaries": outlier_boundaries,  # Card-specific boundaries for extreme cards
    }


def _detect_outlier_cards(cards: list[Card]) -> dict[str, float]:
    """Detect cards with extreme efficiency requiring custom boundaries.

    This function identifies cards that are significantly more efficient than the
    median card in the pool. Such outliers need more aggressive boundaries to be
    properly balanced without destroying normal cards.

    Algorithm:
    1. Calculate damage-per-mana efficiency for all cards
    2. Find median efficiency
    3. Flag outliers based on ratio to median:
       - >5x median → 0.05 boundary (extreme outlier, needs 95% nerf potential)
       - >3x median → 0.10 boundary (major outlier, needs 90% nerf potential)

    Example:
        interview_demo.csv has QuickStrike with 25 dmg/1 mana = 25.0 efficiency
        Median efficiency is ~4.0
        QuickStrike is 6.25x median → flagged with 0.05 boundary
        This allows QuickStrike to be nerfed to 2 damage (from 25) if needed

    Args:
        cards: List of Card objects to analyze

    Returns:
        Dictionary mapping card_name → custom min_ratio
        Empty dict if no outliers detected

    Example Output:
        {"QuickStrike": 0.05, "Scout": 0.10}
    """
    # Calculate damage-per-mana efficiency for all cards
    efficiencies: list[tuple[str, float]] = []
    for card in cards:
        if card.cost > 0:  # Avoid division by zero
            # Consider both damage and healing as "effect per mana"
            total_effect = card.damage + (
                card.healing * config.HEALING_EFFICIENCY_MULTIPLIER
            )  # Healing slightly less valuable
            efficiency = total_effect / card.cost
            efficiencies.append((card.name, efficiency))

    if len(efficiencies) < config.OUTLIER_DETECTION_MIN_CARDS:
        # Need at least N cards to calculate meaningful median
        logger.info(
            f"Not enough cards for outlier detection (need {config.OUTLIER_DETECTION_MIN_CARDS}+)"
        )
        return {}

    # Find median efficiency
    sorted_efficiencies = sorted([e[1] for e in efficiencies])
    median_idx = len(sorted_efficiencies) // 2
    median_eff = sorted_efficiencies[median_idx]

    if median_eff == 0:
        # Avoid division by zero if all cards have 0 damage/healing
        logger.warning("Median efficiency is 0, cannot detect outliers")
        return {}

    # Flag outliers based on ratio to median
    outliers: dict[str, float] = {}
    for name, eff in efficiencies:
        ratio_to_median = eff / median_eff

        if ratio_to_median > config.OUTLIER_EXTREME_RATIO:
            # Extreme outlier - needs very aggressive nerfs
            outliers[name] = config.OUTLIER_EXTREME_BOUNDARY
            logger.info(
                f"Outlier detected: {name} (efficiency {eff:.1f} = {ratio_to_median:.1f}x median) → {config.OUTLIER_EXTREME_BOUNDARY * 100:.0f}% boundary"
            )
        elif ratio_to_median > config.OUTLIER_MAJOR_RATIO:
            # Major outlier - needs aggressive nerfs
            outliers[name] = config.OUTLIER_MAJOR_BOUNDARY
            logger.info(
                f"Outlier detected: {name} (efficiency {eff:.1f} = {ratio_to_median:.1f}x median) → {config.OUTLIER_MAJOR_BOUNDARY * 100:.0f}% boundary"
            )

    if outliers:
        logger.info(f"Found {len(outliers)} outlier(s): {list(outliers.keys())}")
    else:
        logger.info("No outliers detected (all cards within 3x median efficiency)")

    return outliers
