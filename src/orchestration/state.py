"""Shared state management for LangGraph workflow.

This module defines the state model and TypedDict structures used by both
simple and LLM agents for card balancing.
"""

from pydantic import BaseModel, Field
from typing_extensions import TypedDict

from src import config
from src.models.card import Card
from src.models.game_state import BalanceGoals, GameConfig


class IterationLog(TypedDict):
    """Single iteration history entry.

    Attributes:
        iteration: Iteration number
        actions: List of actions taken (each action is a dict with details)
        reasoning: LLM reasoning for the actions
        strategy: Strategy used in this iteration
        fitness_score: Fitness score achieved in this iteration
        metrics: Snapshot of balance metrics from this iteration
    """

    iteration: int
    actions: list[dict[str, str]]
    reasoning: str
    strategy: str
    fitness_score: float
    metrics: dict[str, float]  # Contains aggro_wr, control_wr, midrange_wr, avg_turns


class Metrics(TypedDict):
    """Balance metrics from simulation results.

    Attributes:
        aggro_wr: Win rate for aggro deck (0.0-1.0)
        control_wr: Win rate for control deck (0.0-1.0)
        midrange_wr: Win rate for midrange deck (0.0-1.0)
        avg_turns: Average game duration in turns
    """

    aggro_wr: float
    control_wr: float
    midrange_wr: float
    avg_turns: float


class BalanceStateDict(TypedDict):
    """Dictionary representation of BalanceState returned by LangGraph.

    This TypedDict provides type hints for the dictionary that LangGraph returns
    when the agent completes. It matches the BalanceState model fields but as a
    plain dictionary structure.

    All fields are required (always present in final state from LangGraph).
    Fields with None values are typed as `X | None` to allow None.
    """

    # Card data
    current_cards: list[Card]
    original_cards: list[Card]

    # Game configuration
    game_config: GameConfig
    balance_goals: BalanceGoals

    # Iteration tracking
    iteration: int
    max_iterations: int
    history: list[IterationLog]

    # Simulation results
    current_metrics: Metrics | None
    fitness_score: float

    # Agent reasoning
    agent_strategy: str
    next_action: str

    # Stopping conditions
    converged: bool
    stuck_counter: int
    stopping_reason: str  # Detailed explanation of why balancing stopped

    # Regression detection
    best_fitness_window: list[float]
    best_checkpoint_fitness: float
    best_checkpoint_cards: list[Card] | None

    # Progressive boundaries
    current_min_ratio: float
    current_max_ratio: float
    iterations_since_last_modification: int
    boundary_change_history: list[dict[str, object]]
    outlier_boundaries: dict[str, float]  # Maps card_name → custom min_ratio for extreme cards

    # Multi-agent orchestrator tracking (only used in multi-agent mode)
    selected_agent_history: list[str]
    reasoning_log: list[dict[str, object]]


class BalanceState(BaseModel):
    """State passed between LangGraph nodes.

    This is the main state object that flows through the LangGraph workflow.
    It contains all information needed for the agent to make decisions and
    track progress.

    Progressive Boundaries System:
        The agent uses adaptive boundaries to prevent getting stuck on extreme datasets.
        - Starts conservative: 50% of original stat values
        - Lowers automatically when stuck (no modifications for 5 iterations)
        - Progression: 50% → 35% → 25% → 15% (safety floor)
        - Prevents wasted iterations hitting fixed boundary walls

    Attributes:
        current_cards: Current state of cards being balanced
        original_cards: Backup of original cards for comparison
        game_config: Game mechanics configuration
        balance_goals: User-defined balance objectives
        iteration: Current iteration number
        max_iterations: Maximum iterations before stopping
        history: List of iteration logs for tracking progress
        current_metrics: Computed metrics from last simulation
        fitness_score: Overall fitness score (0.0-1.0, higher is better)
        agent_strategy: Current strategy being used
        next_action: Next action to take
        converged: Whether the agent has converged to a solution
        stuck_counter: Counter for tracking when agent is stuck
        stopping_reason: Detailed explanation of why balancing stopped
        best_fitness_window: Track last 3 fitness scores
        best_checkpoint_fitness: Best fitness achieved so far
        best_checkpoint_cards: Checkpoint of best card state
        current_min_ratio: Current minimum stat ratio (adaptive boundary)
        current_max_ratio: Maximum stat ratio (constant at 3.0 = +200% buff limit)
        iterations_since_last_modification: Stuckness counter (triggers boundary lowering)
        boundary_change_history: Audit trail of boundary adjustments
        outlier_boundaries: Card-specific boundaries for extreme cards
        selected_agent_history: List of agent IDs selected each iteration (multi-agent mode)
        reasoning_log: Full agent proposal reasoning for each iteration (multi-agent mode)
    """

    # Card data
    current_cards: list[Card]
    original_cards: list[Card]  # Backup for comparison

    # Game configuration
    game_config: GameConfig
    balance_goals: BalanceGoals

    # Iteration tracking
    iteration: int = 0
    max_iterations: int = 20
    history: list[IterationLog] = Field(default_factory=list)

    # Simulation results
    current_metrics: Metrics | None = None
    fitness_score: float = 0.0

    # Agent reasoning
    agent_strategy: str = "balanced_approach"
    next_action: str = ""

    # Stopping conditions
    converged: bool = False
    stuck_counter: int = 0  # Increments when LLM says "stuck"
    # Resets when "improving"
    # Triggers strategy change at >= 3
    stopping_reason: str = ""  # Detailed explanation of why balancing stopped

    # Regression detection
    best_fitness_window: list[float] = Field(default_factory=list)  # Track last 3 fitness scores
    best_checkpoint_fitness: float = 0.0  # Best fitness achieved so far
    best_checkpoint_cards: list[Card] | None = None  # Checkpoint of best card state

    # Progressive boundaries (adaptive stat modification limits)
    current_min_ratio: float = config.DEFAULT_MIN_RATIO  # Start conservative (50% of original), lowers when stuck
    current_max_ratio: float = config.DEFAULT_MAX_RATIO  # Max stat ratio (stays constant)
    iterations_since_last_modification: int = 0  # Track stuckness (no card mods)
    boundary_change_history: list[dict[str, object]] = Field(default_factory=list)  # Audit trail
    outlier_boundaries: dict[str, float] = Field(default_factory=dict)  # Card-specific boundaries for extreme cards

    # Multi-agent orchestrator tracking (only used in multi-agent mode)
    selected_agent_history: list[str] = Field(default_factory=list)  # Agent IDs selected each iteration
    reasoning_log: list[dict[str, object]] = Field(default_factory=list)  # Full agent proposal reasoning

    # Oscillation prevention (multi-agent mode)
    banned_modifications: set[tuple[str, str]] = Field(default_factory=set)  # Banned (card_name, parameter) combinations
    banned_until_iteration: dict[str, int] = Field(default_factory=dict)  # When each ban expires (key: "card_name|parameter")
    oscillation_strikes: dict[str, int] = Field(default_factory=dict)  # Repeat oscillation tracking (key: "card_name|parameter")
