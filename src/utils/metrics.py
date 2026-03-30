"""Metrics calculation and fitness scoring for balance evaluation.

This module provides functions to calculate balance metrics from simulation
results and compute fitness scores based on user-defined balance goals.
"""

from collections.abc import Sequence
from typing import TYPE_CHECKING

from src.orchestration.state import Metrics
from src.models.game_state import BalanceGoals
from src.simulation.deck_builder import DeckArchetype

if TYPE_CHECKING:
    from src.simulation.game_simulator import MatchupStats


def calculate_metrics(
    matchup_stats: "dict[str, MatchupStats]",
    deck_names: Sequence[str | DeckArchetype]
) -> Metrics:
    """Calculate balance metrics from matchup simulation results.

    Args:
        matchup_stats: Results from simulate_matchups()
        deck_names: List of deck names (should be ["aggro", "control", "midrange"] or DeckArchetype enums)

    Returns:
        Metrics with win rates and average turns
    """
    # Normalize deck_names to lowercase strings (handle both str and DeckArchetype enum)
    deck_names_normalized = [
        name.value if isinstance(name, DeckArchetype) else str(name).lower()
        for name in deck_names
    ]

    # Calculate win rates for each deck
    deck_records: dict[str, dict[str, int]] = {name: {"wins": 0, "games": 0} for name in deck_names_normalized}

    total_turns = 0
    total_games = 0

    for stats in matchup_stats.values():
        # Track deck1 record
        if stats.deck1_name in deck_records:
            deck_records[stats.deck1_name]["wins"] += stats.deck1_wins
            deck_records[stats.deck1_name]["games"] += stats.total_games

        # Track deck2 record (if different)
        if stats.deck2_name != stats.deck1_name and stats.deck2_name in deck_records:
            deck_records[stats.deck2_name]["wins"] += stats.deck2_wins
            deck_records[stats.deck2_name]["games"] += stats.total_games

        # Accumulate game duration
        total_turns += stats.avg_turns * stats.total_games
        total_games += stats.total_games

    # Calculate win rates
    winrates: dict[str, float] = {}
    for deck_name, record in deck_records.items():
        if record["games"] > 0:
            winrates[deck_name] = record["wins"] / record["games"]
        else:
            winrates[deck_name] = 0.0

    # Calculate average game duration
    avg_turns = total_turns / total_games if total_games > 0 else 0.0

    return Metrics(
        aggro_wr=winrates.get(DeckArchetype.AGGRO.value, 0.0),
        control_wr=winrates.get(DeckArchetype.CONTROL.value, 0.0),
        midrange_wr=winrates.get(DeckArchetype.MIDRANGE.value, 0.0),
        avg_turns=avg_turns
    )


def calculate_fitness(metrics: Metrics, goals: BalanceGoals) -> float:
    """Calculate overall fitness score (0.0 to 1.0, higher is better).

    Fitness is calculated as: 1.0 - weighted_average_deviation

    Args:
        metrics: Calculated metrics from simulations
        goals: User-defined balance goals

    Returns:
        Fitness score from 0.0 (terrible) to 1.0 (perfect)
    """
    deviations: list[float] = []
    weights: list[float] = []

    # Win rate deviation
    if goals.deck_winrate_enabled:
        winrate_dev = calculate_winrate_deviation(metrics, goals)
        deviations.append(winrate_dev)
        weights.append(goals.winrate_weight)

    # Game duration deviation
    if goals.game_duration_enabled:
        duration_dev = calculate_duration_deviation(metrics, goals)
        deviations.append(duration_dev)
        weights.append(goals.duration_weight)

    # Cost efficiency deviation (placeholder - not fully implemented in PoC)
    if goals.cost_efficiency_enabled:
        efficiency_dev = calculate_efficiency_deviation(metrics, goals)
        deviations.append(efficiency_dev)
        weights.append(goals.efficiency_weight)

    # Calculate weighted average deviation
    if not deviations:
        return 0.0  # No goals enabled

    total_weight = sum(weights)
    weighted_deviation = sum(d * w for d, w in zip(deviations, weights)) / total_weight

    # Fitness is inverse of deviation (clamped to [0, 1])
    fitness = max(0.0, min(1.0, 1.0 - weighted_deviation))

    return fitness


def calculate_winrate_deviation(metrics: Metrics, goals: BalanceGoals) -> float:
    """Calculate deviation from target win rate range.

    Target: All decks should win 45-55% of games (balanced)

    Args:
        metrics: Calculated metrics
        goals: Balance goals with target winrate range

    Returns:
        Deviation from 0.0 (perfect) to 1.0+ (very imbalanced)
    """
    target_min = goals.target_winrate_min
    target_max = goals.target_winrate_max

    # Check all three deck win rates
    winrates = [metrics["aggro_wr"], metrics["control_wr"], metrics["midrange_wr"]]

    deviations: list[float] = []
    for wr in winrates:
        if wr < target_min:
            # Below range
            deviation = (target_min - wr) / target_min if target_min > 0 else 0.0
        elif wr > target_max:
            # Above range
            deviation = (wr - target_max) / (1.0 - target_max) if target_max < 1.0 else 0.0
        else:
            # Within range
            deviation = 0.0

        deviations.append(deviation)

    # Return maximum deviation (worst offender)
    return max(deviations) if deviations else 0.0


def calculate_duration_deviation(metrics: Metrics, goals: BalanceGoals) -> float:
    """Calculate deviation from target game duration.

    Target: Games should last 8-12 turns (not too fast, not too slow)

    Args:
        metrics: Calculated metrics
        goals: Balance goals with target turn range

    Returns:
        Deviation from 0.0 (perfect) to 1.0+ (very wrong duration)
    """
    target_min = goals.target_turns_min
    target_max = goals.target_turns_max
    avg_turns = metrics["avg_turns"]

    if avg_turns < target_min:
        # Games too short
        deviation = (target_min - avg_turns) / target_min if target_min > 0 else 0.0
    elif avg_turns > target_max:
        # Games too long
        # Use a reasonable max (e.g., 50 turns as absolute worst case)
        max_reasonable = 50.0
        deviation = (avg_turns - target_max) / (max_reasonable - target_max)
    else:
        # Within range
        deviation = 0.0

    return min(deviation, 1.0)  # Cap at 1.0


def calculate_efficiency_deviation(metrics: Metrics, goals: BalanceGoals) -> float:
    """Calculate deviation from target damage-per-mana efficiency.

    Note: This is a simplified placeholder for PoC. Full implementation
    would track damage-per-mana ratios from simulation data.

    Args:
        metrics: Calculated metrics
        goals: Balance goals with efficiency targets

    Returns:
        Deviation from 0.0 (perfect) to 1.0+ (inefficient)
    """
    # Placeholder: Use avg_turns as proxy for efficiency
    # Shorter games = more efficient (higher damage/mana ratio)
    # Longer games = less efficient (lower damage/mana ratio)

    # If games are in target duration, efficiency is likely fine
    target_min = goals.target_turns_min
    target_max = goals.target_turns_max
    avg_turns = metrics["avg_turns"]

    if target_min <= avg_turns <= target_max:
        # Within target duration implies reasonable efficiency
        return 0.0
    else:
        # Outside target duration implies possible efficiency issues
        # Use small penalty (efficiency is lower priority)
        return 0.2


def get_fitness_breakdown(metrics: Metrics, goals: BalanceGoals) -> dict[str, float]:
    """Get detailed breakdown of fitness components.

    Useful for debugging and displaying why fitness is low.

    Args:
        metrics: Calculated metrics
        goals: Balance goals

    Returns:
        Dictionary with individual deviations and overall fitness
    """
    breakdown: dict[str, float] = {}

    if goals.deck_winrate_enabled:
        breakdown["winrate_deviation"] = calculate_winrate_deviation(metrics, goals)

    if goals.game_duration_enabled:
        breakdown["duration_deviation"] = calculate_duration_deviation(metrics, goals)

    if goals.cost_efficiency_enabled:
        breakdown["efficiency_deviation"] = calculate_efficiency_deviation(metrics, goals)

    breakdown["overall_fitness"] = calculate_fitness(metrics, goals)

    return breakdown
