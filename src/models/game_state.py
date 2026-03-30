"""Game game_config and balance goals models.

This module defines the configuration models for game mechanics and
balance objectives used by the auto-balancer system.
"""

from pydantic import BaseModel, field_validator, ValidationInfo
from typing_extensions import override


class GameConfig(BaseModel):
    """Defines how the game is played.

    Attributes:
        game_type: Type of game mechanics (default: "turn_based")
        starting_hp: Player starting health points
        starting_mana: Player starting mana
        max_mana: Maximum mana a player can have
        mana_per_turn: Mana gained each turn
        spell_mechanics: How spells work (default: "instant_effect")
        minion_mechanics: How minions work (default: "persistent_unit")
        taunt_enabled: Whether taunt mechanic is enabled
        critical_hits_enabled: Whether critical hits are enabled
        win_condition: How a player wins (default: "enemy_hp_zero")
        draw_condition: When the game ends in a draw (default: "turn_limit_50")
    """

    game_type: str = "turn_based"
    starting_hp: int = 100
    starting_mana: int = 3
    max_mana: int = 10
    mana_per_turn: int = 1

    # Card mechanics
    spell_mechanics: str = "instant_effect"
    minion_mechanics: str = "persistent_unit"

    # Combat rules
    taunt_enabled: bool = True

    # Win/loss conditions
    win_condition: str = "enemy_hp_zero"
    draw_condition: str = "turn_limit_50"

    @field_validator("starting_hp", "max_mana")
    @classmethod
    def validate_positive(cls, v: int, info: ValidationInfo) -> int:
        """Validate that HP and max mana are positive."""
        if v <= 0:
            raise ValueError(f"{info.field_name} must be positive, got {v}")
        return v

    @field_validator("starting_mana", "mana_per_turn")
    @classmethod
    def validate_non_negative(cls, v: int, info: ValidationInfo) -> int:
        """Validate that starting mana and mana per turn are non-negative."""
        if v < 0:
            raise ValueError(f"{info.field_name} cannot be negative, got {v}")
        return v


class BalanceGoals(BaseModel):
    """User-defined goals for balance.

    Attributes:
        deck_winrate_enabled: Whether to balance deck winrates
        target_winrate_min: Minimum acceptable winrate (0.0-1.0)
        target_winrate_max: Maximum acceptable winrate (0.0-1.0)
        winrate_weight: Weight for winrate in fitness calculation
        game_duration_enabled: Whether to balance game duration
        target_turns_min: Minimum acceptable game turns
        target_turns_max: Maximum acceptable game turns
        duration_weight: Weight for duration in fitness calculation
        cost_efficiency_enabled: Whether to balance cost efficiency
        target_damage_per_mana_min: Minimum damage per mana
        target_damage_per_mana_max: Maximum damage per mana
        efficiency_weight: Weight for efficiency in fitness calculation
        card_diversity_enabled: Whether to ensure card diversity (optional)
    """

    # Deck winrate balance
    deck_winrate_enabled: bool = True
    target_winrate_min: float = 0.45
    target_winrate_max: float = 0.55
    winrate_weight: float = 1.0

    # Game duration
    game_duration_enabled: bool = True
    target_turns_min: int = 8
    target_turns_max: int = 12
    duration_weight: float = 0.8

    # Cost efficiency
    cost_efficiency_enabled: bool = True
    target_damage_per_mana_min: float = 10.0
    target_damage_per_mana_max: float = 15.0
    efficiency_weight: float = 0.6

    # Card diversity (optional for PoC)
    card_diversity_enabled: bool = False

    @field_validator("target_winrate_min", "target_winrate_max")
    @classmethod
    def validate_winrate_range(cls, v: float, info: ValidationInfo) -> float:
        """Validate that winrate is between 0.0 and 1.0."""
        if not 0.0 <= v <= 1.0:
            raise ValueError(f"{info.field_name} must be between 0.0 and 1.0, got {v}")
        return v

    @field_validator("target_turns_min", "target_turns_max")
    @classmethod
    def validate_turns_positive(cls, v: int, info: ValidationInfo) -> int:
        """Validate that turn counts are positive."""
        if v <= 0:
            raise ValueError(f"{info.field_name} must be positive, got {v}")
        return v

    @override
    def model_post_init(self, __context: object) -> None:
        """Validate ranges after all fields are set."""
        if self.target_winrate_min > self.target_winrate_max:
            raise ValueError(
                f"target_winrate_min ({self.target_winrate_min}) " +
                f"cannot be greater than target_winrate_max ({self.target_winrate_max})"
            )
        if self.target_turns_min > self.target_turns_max:
            raise ValueError(
                f"target_turns_min ({self.target_turns_min}) " +
                f"cannot be greater than target_turns_max ({self.target_turns_max})"
            )
