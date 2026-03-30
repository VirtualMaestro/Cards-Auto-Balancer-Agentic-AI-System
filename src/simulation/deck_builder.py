"""Deck builder for generating archetype decks.

This module provides the DeckBuilder class which creates aggro, control,
and midrange decks from a card pool for simulation testing.

The module supports adaptive deck sizing and configurable formats for different
card games (Hearthstone, MTG, Pokemon, custom games).
"""

from dataclasses import dataclass
from enum import StrEnum

from src import config
from src.models.card import Card, CardEffect, CardType


class DeckArchetype(StrEnum):
    """Deck archetype types for card game simulation.

    This enum provides type safety for deck archetype names throughout the system.
    Values are lowercase strings matching existing dictionary keys and metrics.

    Usage:
        >>> DeckArchetype.AGGRO
        'aggro'
        >>> DeckArchetype("control")
        <DeckArchetype.CONTROL: 'control'>
    """
    AGGRO = "aggro"
    CONTROL = "control"
    MIDRANGE = "midrange"


# Deck building constants (defaults for standard format) - imported from config
DECK_SIZE: int = config.DECK_SIZE
MAX_DUPLICATES: int = config.MAX_DUPLICATES
MIN_CARD_POOL: int = config.MIN_CARD_POOL


@dataclass
class DeckBuildingConfig:
    """Configuration for deck building across different game formats.

    This class allows customization of deck construction parameters for various
    card game formats (Hearthstone, MTG, Pokemon, Yu-Gi-Oh!, custom games).

    Attributes:
        standard_deck_size: Deck size for standard format (default: 30 for Hearthstone)
        max_duplicates: Maximum copies of each card (default: 2 for Hearthstone)
        min_card_pool: Minimum cards required for simulation (default: 5)
        enable_adaptive_sizing: Auto-calculate deck size based on card pool (default: True)

    Examples:
        # Hearthstone format (default)
        config = DeckBuildingConfig()

        # Magic: The Gathering format
        config = DeckBuildingConfig(
            standard_deck_size=60,
            max_duplicates=4,
            min_card_pool=15,
            enable_adaptive_sizing=True
        )

        # Pokemon TCG format
        config = DeckBuildingConfig(
            standard_deck_size=60,
            max_duplicates=4,
            min_card_pool=15,
            enable_adaptive_sizing=True
        )

        # Yu-Gi-Oh! format
        config = DeckBuildingConfig(
            standard_deck_size=40,
            max_duplicates=3,
            min_card_pool=13,
            enable_adaptive_sizing=True
        )

        # Custom small format (disable adaptive sizing)
        config = DeckBuildingConfig(
            standard_deck_size=20,
            max_duplicates=2,
            min_card_pool=10,
            enable_adaptive_sizing=False
        )
    """

    standard_deck_size: int = 30
    max_duplicates: int = 2
    min_card_pool: int = 5
    enable_adaptive_sizing: bool = True


def calculate_deck_params(
    cards: list[Card],
    config: DeckBuildingConfig | None = None
) -> tuple[int, int]:
    """Calculate optimal deck size and max duplicates based on card pool size.

    This function adapts deck construction to work with any card pool size,
    making the system flexible for different game formats (small pools, MTG, Pokemon, etc.).

    Default Strategy (Hearthstone-like):
    - >= 16 cards: 30-card decks, 2 duplicates (standard format, requires 15 cards)
    - 13-15 cards: 24-card decks, 2 duplicates (small-medium format, requires 12 cards)
    - 10-12 cards: 20-card decks, 2 duplicates (small pool format, requires 10 cards)
    - 5-9 cards: (card_count × 2)-card decks, 2 duplicates (tiny pool format)
    - < 5 cards: Insufficient for meaningful simulation (raises error)

    CRITICAL FIX: This adaptive sizing ensures archetype differentiation.
    With 15 cards and 30-card decks (max 2 dup), min_unique_cards = 15,
    meaning all three archetypes would have IDENTICAL cards. By using 24-card
    decks instead (requires 12 cards), we ensure 3-5 cards can be archetype-specific.

    With Custom Config:
    - Can specify different standard_deck_size (e.g., 60 for MTG)
    - Can specify different max_duplicates (e.g., 4 for MTG)
    - Can disable adaptive sizing to always use standard_deck_size

    Args:
        cards: Pool of available cards
        config: Optional DeckBuildingConfig for custom game formats (default: Hearthstone)

    Returns:
        Tuple of (deck_size, max_duplicates)

    Raises:
        ValueError: If card pool is smaller than minimum required

    Examples:
        # Default Hearthstone format
        deck_size, max_dups = calculate_deck_params(cards)

        # MTG format (60-card decks, 4 duplicates)
        mtg_config = DeckBuildingConfig(standard_deck_size=60, max_duplicates=4)
        deck_size, max_dups = calculate_deck_params(cards, mtg_config)
    """
    # Use default config if none provided
    if config is None:
        config = DeckBuildingConfig()

    card_count: int = len(cards)

    # Check minimum card pool requirement
    if card_count < config.min_card_pool:
        raise ValueError(
            f"Card pool too small: {card_count} cards. " +
            f"Need at least {config.min_card_pool} cards for meaningful simulation."
        )

    # If adaptive sizing is disabled, always use standard deck size
    if not config.enable_adaptive_sizing:
        return config.standard_deck_size, config.max_duplicates

    # Adaptive sizing based on card pool (scales to standard_deck_size)
    # CRITICAL FIX: Adjusted thresholds to prevent identical decks
    #
    # With standard_deck_size=30 and max_duplicates=2:
    # - 30-card deck requires (30 + 2 - 1) // 2 = 15 unique cards minimum
    # - If pool has exactly 15 cards, all archetypes get identical composition!
    #
    # Solution: Require 16+ cards for 30-card decks, use 24-card for 13-15 cards

    # Standard format: >= 16 cards → 30-card decks (requires 15 cards, safe)
    standard_threshold: int = (config.standard_deck_size + config.max_duplicates - 1) // config.max_duplicates + 1
    if card_count >= standard_threshold:
        return config.standard_deck_size, config.max_duplicates

    # Small-medium format: 13-15 cards → 24-card decks (requires 12 cards, allows 3-5 for differentiation)
    medium_threshold: int = standard_threshold - 3
    if card_count >= medium_threshold:
        return (config.standard_deck_size * 4) // 5, config.max_duplicates  # 80% of standard (30 * 0.8 = 24)

    # Small pool format: 10-12 cards → 20-card decks (requires 10 cards, allows 2-3 for differentiation)
    small_threshold: int = config.standard_deck_size // 3
    if card_count >= small_threshold:
        return (config.standard_deck_size * 2) // 3, config.max_duplicates  # 67% of standard (30 * 0.67 = 20)

    # Tiny pool format: < 10 cards → card_count × 2 decks
    # This ensures we can fill the deck with max duplicates per card
    return card_count * 2, config.max_duplicates


class DeckBuilder:
    """Generates test decks representing different playstyles.

    This class creates three archetype decks (aggro, control, midrange)
    from a given card pool. Deck size adapts automatically based on card pool:
    - 16+ cards: 30-card decks (requires 15 cards, allows differentiation)
    - 13-15 cards: 24-card decks (requires 12 cards, ensures archetype diversity)
    - 10-12 cards: 20-card decks (requires 10 cards, minimal differentiation)
    - 5-9 cards: (card_count × 2)-card decks (tiny pools)
    All formats use max 2 duplicates per card.

    CRITICAL: The 13-15 card threshold prevents identical decks. With 15 cards
    and 30-card decks (max 2 dup), all archetypes would have identical composition.
    """

    @staticmethod
    def generate_archetypes(cards: list[Card]) -> dict[DeckArchetype, list[Card]]:
        """Generate aggro, control, and midrange decks from card pool.

        Deck size adapts automatically to card pool size for maximum flexibility.

        CRITICAL FIX: Penalizes cross-archetype overlap to ensure archetypes use
        different cards. This gives agents independent levers to pull when balancing.
        Old behavior: All archetypes shared Dragon, Knight, Meteor → buffing/nerfing
        affected all archetypes equally → oscillation without convergence.

        FIX (2025-11-17): Scale overlap penalty with pool size. Large pools (≥40 cards)
        use relaxed penalty (0.85) to allow sharing finishers, while small pools keep
        strict penalty (0.6) for differentiation.

        Args:
            cards: Pool of available cards (minimum 5 cards)

        Returns:
            Dictionary with keys "aggro", "control", "midrange" mapping to deck lists

        Raises:
            ValueError: If card pool has fewer than 5 cards
        """
        # Calculate optimal deck parameters based on card pool size
        deck_size, max_duplicates = calculate_deck_params(cards)

        # FIX #3: Calculate overlap penalty based on pool size
        # Large pools can afford to share cards, small pools need strict differentiation
        card_pool_size = len(cards)
        overlap_penalty = 0.90 if card_pool_size >= 40 else 0.6

        # Build archetypes sequentially with cross-archetype overlap penalty
        # 1. Aggro built first (no penalty)
        aggro_deck = DeckBuilder._build_aggro(cards, deck_size, max_duplicates, overlap_penalty=overlap_penalty)
        aggro_cards_used = set(card.name for card in aggro_deck)

        # 2. Control built second (penalized for using aggro's cards)
        control_deck = DeckBuilder._build_control(
            cards, deck_size, max_duplicates,
            already_used_cards=aggro_cards_used,
            overlap_penalty=overlap_penalty
        )
        control_cards_used = set(card.name for card in control_deck)

        # 3. Midrange built third (penalized for using aggro's or control's cards)
        midrange_deck = DeckBuilder._build_midrange(
            cards, deck_size, max_duplicates,
            already_used_cards=aggro_cards_used | control_cards_used,
            overlap_penalty=overlap_penalty
        )

        return {
            DeckArchetype.AGGRO: aggro_deck,
            DeckArchetype.CONTROL: control_deck,
            DeckArchetype.MIDRANGE: midrange_deck,
        }

    @staticmethod
    def _build_aggro(
        cards: list[Card],
        deck_size: int,
        max_duplicates: int,
        already_used_cards: set[str] | None = None,
        overlap_penalty: float = 0.6
    ) -> list[Card]:
        """Build aggro deck (low cost, high damage).

        Strategy:
        - Prioritize low-cost cards (1-3 mana)
        - Prefer high damage output
        - Avoid healing/defensive cards

        Args:
            cards: Card pool
            deck_size: Target deck size (adaptive based on card pool)
            max_duplicates: Maximum copies of each card allowed
            already_used_cards: Card names already used by other archetypes (for overlap penalty)
            overlap_penalty: Penalty multiplier for shared cards (0.6 for small pools, 0.85 for large)

        Returns:
            Aggro deck with specified size
        """
        # Score cards for aggro: low cost + high damage is best
        scored_cards: list[tuple[float, Card]] = []
        if already_used_cards is None:
            already_used_cards = set()

        for card in cards:
            # Aggro score: damage output - cost penalty + minion bonus
            damage_score = card.damage
            cost_penalty = card.cost * 5  # HEAVILY penalize high cost for aggro
            minion_bonus = 5 if card.card_type == CardType.MINION else 0  # Prefer minions (persistent damage)

            # Give pure healing cards very low score instead of filtering them out
            # (need to keep all cards available to meet deck size requirements)
            if card.damage == 0 and card.healing > 0:
                aggro_score = -100.0  # Very low score but still include
            else:
                aggro_score = float(damage_score - cost_penalty + minion_bonus)

            # CRITICAL FIX: Cross-archetype overlap penalty
            # Cards already used in other archetypes get penalty based on cost
            # High-cost finishers (cost >= 7) get stronger penalty to force differentiation
            # This gives agents independent levers (nerfing Dragon only affects one archetype)
            if card.name in already_used_cards:
                # FIX #3: Use dynamic penalty based on pool size
                penalty = 0.3 if card.cost >= 7 else overlap_penalty
                aggro_score *= penalty

            scored_cards.append((aggro_score, card))

        # Sort by score (descending)
        scored_cards.sort(key=lambda x: x[0], reverse=True)

        # Use all cards (sorted by score)
        priority_cards = [card for _, card in scored_cards]
        return DeckBuilder._fill_deck(priority_cards, deck_size, max_duplicates)

    @staticmethod
    def _build_control(
        cards: list[Card],
        deck_size: int,
        max_duplicates: int,
        already_used_cards: set[str] | None = None,
        overlap_penalty: float = 0.6
    ) -> list[Card]:
        """Build control deck (healing, curve-friendly, defensive).

        Strategy:
        - Prioritize healing cards
        - CRITICAL FIX: Enforce early-game curve (costs 3-6 rewarded, >7 penalized)
        - Prefer high armor minions (taunts)
        - Ensure deck has plays before turn 5 (early-defense bonus)
        - FIX (2025-11-17): Guarantee finishers and reduce heal spam in large pools

        Args:
            cards: Card pool
            deck_size: Target deck size (adaptive based on card pool)
            max_duplicates: Maximum copies of each card allowed
            already_used_cards: Card names already used by other archetypes (for overlap penalty)
            overlap_penalty: Penalty multiplier for shared cards (0.6 for small pools, 0.85 for large)

        Returns:
            Control deck with specified size, early-game survival, and finishing power
        """
        # FIX #4: Scale multipliers for large pools to prevent heal spam
        card_pool_size = len(cards)
        if card_pool_size >= 40:
            healing_multiplier = 1.0  # Reduced from 2.0
            armor_multiplier = 0.3    # Reduced from 1.0
        else:
            healing_multiplier = 2.0  # Original for small pools
            armor_multiplier = 1.0

        # Score cards for control: healing + armor + taunt + CURVE-FRIENDLY cost
        scored_cards: list[tuple[float, Card]] = []
        if already_used_cards is None:
            already_used_cards = set()

        for card in cards:
            healing_score = card.healing * healing_multiplier
            armor_score = card.armor * armor_multiplier if card.card_type == CardType.MINION else 0
            taunt_bonus = 20 if CardEffect.TAUNT in card.effects else 0
            damage_score = card.damage * 1.0  # Finishers compete equally with heals (large pools)

            # FIX #1: Finisher bonus - ensure control can close games
            finisher_bonus = 0
            if card.damage >= 20 or CardEffect.LIFESTEAL in card.effects:
                finisher_bonus = 50  # Strong priority for finishers (large pools need distinct win conditions)

            # CRITICAL FIX: Curve-friendly cost scoring (rewards 3-6, penalizes >7)
            # Old logic: cost_bonus = card.cost * 2 (Dragon at 7 cost = +14, dominates)
            # New logic: Reward mid-cost, penalize late-game unless taunt/healing
            if 3 <= card.cost <= 6:
                cost_score = 15  # Reward mid-cost cards (4-5-6 mana plays)
            elif card.cost <= 2:
                cost_score = 10  # Early cards are okay
            elif card.cost >= 7:
                # Late-game cards penalized UNLESS they have defensive utility OR are finishers
                has_defensive_utility = card.healing > 0 or CardEffect.TAUNT in card.effects
                is_finisher = card.damage >= 20
                cost_score = 5 if (has_defensive_utility or is_finisher) else -10
            else:
                cost_score = 0

            # CRITICAL FIX: Early-defense bonus (cards ≤4 cost with healing/taunt/armor)
            # Ensures control deck has plays on turns 1-4 to survive aggro rush
            is_early_game = card.cost <= 4
            has_defensive_stats = card.healing > 0 or card.armor > 20 or CardEffect.TAUNT in card.effects
            early_defense_bonus = 25 if (is_early_game and has_defensive_stats) else 0

            control_score = (
                healing_score + armor_score + taunt_bonus + damage_score +
                finisher_bonus + cost_score + early_defense_bonus
            )

            # CRITICAL FIX: Cross-archetype overlap penalty
            # Cards already used in other archetypes get penalty based on cost
            # High-cost finishers (cost >= 7) get stronger penalty to force differentiation
            # This gives agents independent levers (nerfing Dragon only affects one archetype)
            if card.name in already_used_cards:
                # FIX #3: Use dynamic penalty based on pool size
                penalty = 0.3 if card.cost >= 7 else overlap_penalty
                control_score *= penalty

            scored_cards.append((control_score, card))

        # Sort by score (descending)
        scored_cards.sort(key=lambda x: x[0], reverse=True)

        # Use all scored cards
        priority_cards = [card for _, card in scored_cards]
        deck = DeckBuilder._fill_deck(priority_cards, deck_size, max_duplicates)

        # FIX #2: Enforce minimum damage cards to guarantee win conditions
        deck = DeckBuilder._ensure_control_finishers(deck, cards, deck_size, max_duplicates)

        return deck

    @staticmethod
    def _build_midrange(
        cards: list[Card],
        deck_size: int,
        max_duplicates: int,
        already_used_cards: set[str] | None = None,
        overlap_penalty: float = 0.6
    ) -> list[Card]:
        """Build midrange deck (balanced, costs 4-6).

        Strategy:
        - Prioritize mid-cost cards (4-6 mana)
        - Balance damage and defense
        - Mix of spells and minions

        Args:
            cards: Card pool
            deck_size: Target deck size (adaptive based on card pool)
            max_duplicates: Maximum copies of each card allowed
            already_used_cards: Cards already used by other archetypes (for overlap penalty)
            overlap_penalty: Penalty multiplier for shared cards (0.6 for small pools, 0.85 for large)

        Returns:
            Midrange deck with specified size
        """
        # Initialize already_used_cards if not provided
        if already_used_cards is None:
            already_used_cards = set()
        # Score cards for midrange: prefer 4-6 cost, balanced stats
        scored_cards: list[tuple[float, Card]] = []
        for card in cards:
            # Ideal cost range for midrange (from config)
            if config.MIDRANGE_MIN_COST <= card.cost <= config.MIDRANGE_MAX_COST:
                cost_score = 20
            elif (config.MIDRANGE_MIN_COST - 1) <= card.cost <= (config.MIDRANGE_MAX_COST + 1):
                cost_score = 10  # Adjacent to ideal range (3 or 7)
            else:
                cost_score = 0

            # Balance between offense and defense
            damage_score = card.damage * 0.8
            healing_score = card.healing * 0.8
            armor_score = card.armor * 0.5 if card.card_type == CardType.MINION else 0

            midrange_score = cost_score + damage_score + healing_score + armor_score

            # CRITICAL FIX: Cross-archetype overlap penalty
            # Cards already used in other archetypes get penalty based on cost
            # High-cost finishers (cost >= 7) get stronger penalty to force differentiation
            # This gives agents independent levers (nerfing Dragon only affects one archetype)
            if card.name in already_used_cards:
                # FIX #3: Use dynamic penalty based on pool size
                penalty = 0.3 if card.cost >= 7 else overlap_penalty
                midrange_score *= penalty

            scored_cards.append((midrange_score, card))

        # Sort by score (descending)
        scored_cards.sort(key=lambda x: x[0], reverse=True)

        # Use all scored cards
        priority_cards = [card for _, card in scored_cards]
        return DeckBuilder._fill_deck(priority_cards, deck_size, max_duplicates)

    @staticmethod
    def _ensure_control_finishers(
        deck: list[Card],
        all_cards: list[Card],
        deck_size: int,
        max_duplicates: int
    ) -> list[Card]:
        """Ensure control deck has minimum viable damage cards for win conditions.

        FIX #2 (2025-11-17): Control decks on large pools were being filled with only
        healing/armor cards, resulting in 0% win rate. This method enforces that at
        least 8 damage cards (27% of 30-card deck) are included to guarantee control
        can close games after stabilizing.

        Args:
            deck: Initial control deck (may lack damage)
            all_cards: Full card pool to select additional damage cards from
            deck_size: Target deck size
            max_duplicates: Maximum copies of each card allowed

        Returns:
            Control deck with guaranteed minimum damage cards
        """
        # Count damage cards in current deck (unique names)
        unique_damage_cards = {card.name for card in deck if card.damage > 0}
        min_damage_cards = 8  # At least 8 unique damage cards needed

        if len(unique_damage_cards) >= min_damage_cards:
            return deck  # Already has enough damage cards

        # Find damage cards not yet in deck or underrepresented
        damage_candidates: list[tuple[float, Card]] = []
        deck_card_counts = {}
        for card in deck:
            deck_card_counts[card.name] = deck_card_counts.get(card.name, 0) + 1

        for card in all_cards:
            if card.damage > 0:
                # Score: prioritize high damage cards not yet in deck
                in_deck_count = deck_card_counts.get(card.name, 0)
                if in_deck_count < max_duplicates:
                    # Prefer high-damage finishers
                    score = card.damage * 2.0
                    # Bonus for lifesteal (dual-purpose)
                    if CardEffect.LIFESTEAL in card.effects:
                        score += 20
                    # Slight penalty if already in deck (prefer diversity)
                    score -= in_deck_count * 10
                    damage_candidates.append((score, card))

        # Sort damage candidates by score (descending)
        damage_candidates.sort(key=lambda x: x[0], reverse=True)

        # Replace lowest-scoring heal cards with damage cards
        heal_cards_in_deck = [(i, card) for i, card in enumerate(deck)
                              if card.damage == 0 and card.healing > 0]

        # Calculate how many more unique damage cards we need
        needed_unique = min_damage_cards - len(unique_damage_cards)

        # Replace heal cards with damage cards
        replaced = 0
        for score, damage_card in damage_candidates:
            if replaced >= needed_unique:
                break
            if damage_card.name not in unique_damage_cards:
                # Replace a heal card if available
                if heal_cards_in_deck:
                    idx, _ = heal_cards_in_deck.pop(0)
                    deck[idx] = damage_card
                    unique_damage_cards.add(damage_card.name)
                    replaced += 1

        return deck

    @staticmethod
    def _fill_deck(priority_cards: list[Card], deck_size: int, max_duplicates: int) -> list[Card]:
        """Fill deck using duplicates with adaptive sizing.

        Strategy: Add max_duplicates copies of highest-priority cards first,
        then move to lower-priority cards until deck is full.

        Args:
            priority_cards: Priority cards to include (sorted by score, highest first)
            deck_size: Target deck size (adaptive based on card pool)
            max_duplicates: Maximum copies of each card allowed

        Returns:
            Deck with specified size and duplicate limit

        Raises:
            ValueError: If insufficient cards to build deck with given constraints
        """
        deck: list[Card] = []

        # Calculate minimum unique cards needed
        min_unique_cards: int = (deck_size + max_duplicates - 1) // max_duplicates  # Ceiling division

        if len(priority_cards) < min_unique_cards:
            raise ValueError(
                f"Not enough cards to build {deck_size}-card deck with max {max_duplicates} duplicates: " +
                f"{len(priority_cards)} cards available (need at least {min_unique_cards})"
            )

        # Add cards greedily: add max_duplicates of highest-scoring first
        for card in priority_cards:
            if len(deck) >= deck_size:
                break

            # Add max_duplicates copies of this card
            copies_to_add: int = min(max_duplicates, deck_size - len(deck))
            for _ in range(copies_to_add):
                deck.append(card)

        return deck[:deck_size]  # Ensure exact deck size
