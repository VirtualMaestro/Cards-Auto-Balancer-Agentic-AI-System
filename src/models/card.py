"""Card model for the card battle game.

This module defines the Card model representing individual game cards with their
attributes, mechanics, and metadata for tracking balance changes.
"""

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator
from typing_extensions import override

from src import config


class CardParameter(StrEnum):
    """Card parameters that can be modified during balancing.

    This enum provides type safety for card parameter names throughout the system.
    Values are lowercase strings matching the Card model attributes.

    Usage:
        >>> CardParameter.COST
        'cost'
        >>> CardParameter("damage")
        <CardParameter.DAMAGE: 'damage'>
    """
    COST = "cost"
    DAMAGE = "damage"
    HEALING = "healing"
    ARMOR = "armor"


class CardType(StrEnum):
    """Card types in the game.

    This enum provides type safety for card type values throughout the system.
    Values are lowercase strings matching the database/CSV format.

    Usage:
        >>> CardType.SPELL
        'spell'
        >>> CardType("minion")
        <CardType.MINION: 'minion'>
    """
    SPELL = "spell"
    MINION = "minion"


class CardEffect(StrEnum):
    """Card effects in the game.

    This enum provides type safety for card effect values throughout the system.
    Values are lowercase strings matching the database/CSV format.

    Effects:
        - TAUNT: Defensive minion ability (forces enemy to attack)
        - BURN_1 through BURN_8: Burn damage variants (damage over time)
        - LIFESTEAL: Healing on damage dealt

    Usage:
        >>> CardEffect.TAUNT
        'taunt'
        >>> CardEffect("burn_2")
        <CardEffect.BURN_2: 'burn_2'>
        >>> [CardEffect.TAUNT, CardEffect.BURN_3]
        [<CardEffect.TAUNT: 'taunt'>, <CardEffect.BURN_3: 'burn_3'>]
    """
    TAUNT = "taunt"
    BURN_1 = "burn_1"
    BURN_2 = "burn_2"
    BURN_3 = "burn_3"
    BURN_4 = "burn_4"
    BURN_5 = "burn_5"
    BURN_6 = "burn_6"
    BURN_7 = "burn_7"
    BURN_8 = "burn_8"
    LIFESTEAL = "lifesteal"


class Card(BaseModel):
    """Represents a single card in the game.

    Attributes:
        name: Unique card name
        cost: Mana cost to play the card
        damage: Damage dealt by the card (for spells/minions)
        healing: Healing amount provided by the card
        armor: HP for minions (0 for spells)
        card_type: Type of card (CardType.SPELL or CardType.MINION)
        effects: List of special effects (e.g., [CardEffect.TAUNT, CardEffect.BURN_2])
        original_cost: Original mana cost before balancing (for tracking)
        original_damage: Original damage before balancing (for tracking)
        iteration_modified: Iteration number when last modified (for tracking)
    """

    name: str
    cost: int
    damage: int = 0
    healing: int = 0
    armor: int = 0
    card_type: CardType
    effects: list[CardEffect] = Field(default_factory=list)

    # Metadata for tracking changes
    original_cost: int | None = None
    original_damage: int | None = None
    original_healing: int | None = None
    original_armor: int | None = None

    @field_validator("effects", mode="before")
    @classmethod
    def validate_effects(cls, value: list[str] | list[CardEffect] | list[Any]) -> list[CardEffect]:
        """Convert strings to CardEffect enums for backward compatibility.

        Allows Card objects to be created with string effect values which are
        automatically converted to CardEffect enums. This maintains backward
        compatibility with CSV parsing and database loading.

        Args:
            value: List of effects as strings or enums

        Returns:
            List of CardEffect enum values

        Raises:
            ValueError: If any string is not a valid effect

        Example:
            >>> Card(name="Tank", cost=4, armor=50, card_type="minion", effects=["taunt"])
            Card(name='Tank', effects=[<CardEffect.TAUNT: 'taunt'>], ...)
            >>> Card(name="Pyromancer", cost=5, effects=["burn_3", "taunt"])
            Card(effects=[<CardEffect.BURN_3: 'burn_3'>, <CardEffect.TAUNT: 'taunt'>], ...)
        """
        if not value:
            return []

        result: list[CardEffect] = []
        for item in value:
            if isinstance(item, CardEffect):
                result.append(item)
            elif isinstance(item, str):
                try:
                    result.append(CardEffect(item.lower()))
                except ValueError:
                    valid_effects = ", ".join(e.value for e in CardEffect)
                    raise ValueError(
                        f"Invalid effect '{item}'. Must be one of: {valid_effects}"
                    )
            else:
                raise ValueError(f"Effect must be str or CardEffect, got {type(item)}")

        return result

    @field_validator("card_type", mode="before")
    @classmethod
    def validate_card_type(cls, value: str | CardType) -> CardType:
        """Convert string to CardType enum for backward compatibility.

        Allows Card objects to be created with string values ("spell", "minion")
        which are automatically converted to CardType enums. This maintains
        backward compatibility with CSV parsing and database loading.

        Args:
            value: Card type as string or enum

        Returns:
            CardType enum value

        Raises:
            ValueError: If the string is not a valid card type

        Example:
            >>> Card(name="Fireball", cost=3, damage=40, card_type="spell")
            Card(name='Fireball', card_type=<CardType.SPELL: 'spell'>, ...)
        """
        if isinstance(value, CardType):
            return value
        if isinstance(value, str):
            try:
                return CardType(value.lower())
            except ValueError:
                valid_types = ", ".join(t.value for t in CardType)
                raise ValueError(
                    f"Invalid card_type '{value}'. Must be one of: {valid_types}"
                )
        raise ValueError(f"card_type must be str or CardType, got {type(value)}")

    @override
    def __str__(self) -> str:
        """Human-readable string representation."""
        return (
            f"{self.name} ({self.card_type}): "
            f"Cost={self.cost}, Damage={self.damage}, "
            f"Healing={self.healing}, Armor={self.armor}, "
            f"Effects={self.effects}"
        )

    def backup_original_values(self) -> None:
        """Backup current values as original values if not already set."""
        if self.original_cost is None:
            self.original_cost = self.cost
        if self.original_damage is None:
            self.original_damage = self.damage
        if self.original_healing is None:
            self.original_healing = self.healing
        if self.original_armor is None:
            self.original_armor = self.armor

    def get_stat_bounds(self, stat: str, min_ratio: float = config.DEFAULT_MIN_RATIO, max_ratio: float = config.DEFAULT_MAX_RATIO) -> tuple[int, int]:
        """Get minimum and maximum allowed values for a stat.

        Args:
            stat: Stat name ("cost", "damage", "healing", "armor")
            min_ratio: Minimum ratio of original value (default from config.DEFAULT_MIN_RATIO)
            max_ratio: Maximum ratio of original value (default from config.DEFAULT_MAX_RATIO)

        Returns:
            Tuple of (min_value, max_value) for the stat
        """
        match stat:
            case "cost":
                original = self.original_cost if self.original_cost is not None else self.cost
                min_val = max(0, round(original * min_ratio))
                max_val = min(10, round(original * max_ratio))  # Cap at 10 mana
            case "damage":
                original = self.original_damage if self.original_damage is not None else self.damage
                min_val = max(1, round(original * min_ratio))
                max_val = round(original * max_ratio)
            case "healing":
                original = self.original_healing if self.original_healing is not None else self.healing
                min_val = max(0, round(original * min_ratio))
                max_val = round(original * max_ratio)
            case "armor":
                original = self.original_armor if self.original_armor is not None else self.armor
                min_val = max(1, round(original * min_ratio))
                max_val = round(original * max_ratio)
            case _:
                return (0, 999)  # No bounds for unknown stats

        return (min_val, max_val)

    def clamp_stat(self, stat: str, value: int, min_ratio: float = config.DEFAULT_MIN_RATIO, max_ratio: float = config.DEFAULT_MAX_RATIO) -> int:
        """Clamp a stat value to allowed bounds.

        Args:
            stat: Stat name ("cost", "damage", "healing", "armor")
            value: Proposed new value
            min_ratio: Minimum ratio of original value (default from config.DEFAULT_MIN_RATIO)
            max_ratio: Maximum ratio of original value (default from config.DEFAULT_MAX_RATIO)

        Returns:
            Clamped value within bounds
        """
        min_val, max_val = self.get_stat_bounds(stat, min_ratio, max_ratio)
        return max(min_val, min(max_val, value))
