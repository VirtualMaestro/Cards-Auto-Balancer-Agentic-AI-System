"""Hearthstone plugin for card balancing system.

This module provides the reference implementation of the GamePlugin protocol
for Hearthstone. It handles parsing/exporting Hearthstone CSV format and
provides game-specific validation and defaults.
"""

import csv
from io import StringIO
from typing import Any, cast

from src.models.card import Card, CardEffect, CardType
from src.plugins.registry import PluginRegistry


class HearthstonePlugin:
    """Hearthstone card game plugin.

    Reference implementation of the GamePlugin protocol for Hearthstone.
    Handles Hearthstone-specific CSV format, validation rules, and default settings.

    CSV Format:
        card_name,cost,damage,healing,armor,card_type,effects
        Fireball,3,40,0,0,spell,
        Tank,4,10,0,50,minion,taunt
        Pyromancer,5,30,0,30,minion,burn_3|taunt

    Validation Rules:
        - Cost: 0-10 mana
        - Card types: "spell" or "minion"
        - Spells cannot have armor
        - All stats must be non-negative
    """

    game_id = "hearthstone"
    game_name = "Hearthstone"

    def parse_cards(self, file_content: str) -> list[Card]:
        """Parse Hearthstone CSV format to Card objects.

        Args:
            file_content: CSV content as string

        Returns:
            List of Card objects

        Raises:
            ValueError: If CSV is malformed or contains invalid data

        Example:
            plugin = HearthstonePlugin()
            with open("cards.csv") as f:
                cards = plugin.parse_cards(f.read())
        """
        cards = []
        reader = csv.DictReader(StringIO(file_content))

        # Validate CSV has required columns
        if reader.fieldnames is None:
            raise ValueError("CSV file is empty or has no header")

        required_columns = {"card_name", "cost", "card_type"}
        missing_columns = required_columns - set(reader.fieldnames)
        if missing_columns:
            raise ValueError(
                f"Missing required columns: {', '.join(sorted(missing_columns))}"
            )

        # Parse each row
        for line_num, row in enumerate(reader, start=2):  # Start at 2 (after header)
            try:
                # Parse effects (pipe-separated or empty)
                effects_str = row.get("effects", "").strip()
                effects = (
                    [e.strip() for e in effects_str.split("|") if e.strip()]
                    if effects_str
                    else []
                )

                # Create card
                # Note: card_type string is converted to CardType enum by Pydantic validator
                # Note: effects list[str] is converted to list[CardEffect] by Pydantic validator
                card = Card(
                    name=row["card_name"].strip(),
                    cost=int(row["cost"]),
                    damage=int(row.get("damage", 0)),
                    healing=int(row.get("healing", 0)),
                    armor=int(row.get("armor", 0)),
                    card_type=cast(CardType, row["card_type"].strip()),
                    effects=cast(list[CardEffect], effects),
                )

                # Validate card with detailed error message
                is_valid, error_msg = self.validate_card(card)
                if not is_valid:
                    raise ValueError(error_msg)

                cards.append(card)

            except (ValueError, KeyError) as e:
                raise ValueError(f"Error on line {line_num}: {e}")

        if not cards:
            raise ValueError("No cards found in CSV file")

        return cards

    def export_cards(self, cards: list[Card]) -> str:
        """Export Card objects to Hearthstone CSV format.

        Args:
            cards: List of Card objects to export

        Returns:
            CSV-formatted string

        Example:
            plugin = HearthstonePlugin()
            csv_content = plugin.export_cards(balanced_cards)
            with open("balanced.csv", "w") as f:
                f.write(csv_content)
        """
        output = StringIO()
        fieldnames = [
            "card_name",
            "cost",
            "damage",
            "healing",
            "armor",
            "card_type",
            "effects",
        ]
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()

        for card in cards:
            # Join effects with pipe separator
            effects_str = "|".join(card.effects) if card.effects else ""

            writer.writerow(
                {
                    "card_name": card.name,
                    "cost": card.cost,
                    "damage": card.damage,
                    "healing": card.healing,
                    "armor": card.armor,
                    "card_type": card.card_type,
                    "effects": effects_str,
                }
            )

        return output.getvalue()

    def validate_card(self, card: Card) -> tuple[bool, str | None]:
        """Validate Hearthstone card constraints.

        Validation rules:
        - Card name must not be empty
        - Cost must be 0-10 (Hearthstone mana limit)
        - Card type must be "spell" or "minion"
        - All stats (damage, healing, armor) must be non-negative
        - Spells cannot have armor (armor is for minions only)

        Args:
            card: Card object to validate

        Returns:
            Tuple of (is_valid, error_message). error_message is None if valid.

        Example:
            plugin = HearthstonePlugin()
            is_valid, error = plugin.validate_card(card)
            if not is_valid:
                print(f"Invalid card: {error}")
        """
        # Name required
        if not card.name or not card.name.strip():
            return (False, "Card name cannot be empty")

        # Cost: 0-10 mana (Hearthstone maximum)
        if card.cost < 0:
            return (False, "Card cost cannot be negative")
        if card.cost > 10:
            return (False, "Card cost cannot exceed 10")

        # Card type: spell or minion only
        # Note: card_type is already validated as CardType enum by Pydantic
        # This check ensures the enum value is one we recognize
        if card.card_type not in (CardType.SPELL, CardType.MINION):
            valid_types = ", ".join(t.value for t in CardType)
            return (
                False,
                f"Invalid card_type '{card.card_type}'. Must be one of: {valid_types}",
            )

        # Non-negative stats
        if card.damage < 0:
            return (False, "Card damage cannot be negative")
        if card.healing < 0:
            return (False, "Card healing cannot be negative")
        if card.armor < 0:
            return (False, "Card armor cannot be negative")

        # Spells cannot have armor (Hearthstone rule)
        if card.card_type == CardType.SPELL and card.armor > 0:
            return (False, f"Spell '{card.name}' cannot have armor (armor is for minions only)")

        return (True, None)

    def get_default_rules(self) -> dict[str, Any]:
        """Get Hearthstone default game configuration.

        Returns dict compatible with GameConfig constructor.

        Default Rules:
        - Turn-based gameplay
        - Starting HP: 100 (custom for balancing, not actual Hearthstone)
        - Starting mana: 3
        - Max mana: 10 (Hearthstone rule)
        - Mana per turn: 1
        - Taunt enabled: Yes
        - Critical hits: No (not in Hearthstone)

        Returns:
            Dict compatible with GameConfig(**dict)

        Example:
            plugin = HearthstonePlugin()
            rules = plugin.get_default_rules()
            game_config = GameConfig(**rules)
        """
        return {
            "game_type": "turn_based",
            "starting_hp": 100,
            "starting_mana": 3,
            "max_mana": 10,
            "mana_per_turn": 1,
            "spell_mechanics": "instant_effect",
            "minion_mechanics": "persistent_unit",
            "taunt_enabled": True,
            "critical_hits_enabled": False,
            "win_condition": "enemy_hp_zero",
            "draw_condition": "turn_limit_50",
        }

    def get_default_goals(self) -> dict[str, Any]:
        """Get Hearthstone default balance goals.

        Returns dict compatible with BalanceGoals constructor.

        CRITICAL: This dict MUST match the exact schema of BalanceGoals model:
        - deck_winrate_enabled, target_winrate_min, target_winrate_max, winrate_weight
        - game_duration_enabled, target_turns_min, target_turns_max, duration_weight
        - cost_efficiency_enabled, target_damage_per_mana_min, target_damage_per_mana_max, efficiency_weight
        - card_diversity_enabled

        Default Goals:
        - Deck winrates: 45-55% (balanced matchups)
        - Game duration: 8-12 turns (not too fast, not too slow)
        - Cost efficiency: 10-15 damage per mana
        - Card diversity: Disabled (optional feature)

        Returns:
            Dict compatible with BalanceGoals(**dict)

        Example:
            plugin = HearthstonePlugin()
            goals = plugin.get_default_goals()
            balance_goals = BalanceGoals(**goals)
        """
        return {
            # Deck winrate balance
            "deck_winrate_enabled": True,
            "target_winrate_min": 0.45,
            "target_winrate_max": 0.55,
            "winrate_weight": 1.0,
            # Game duration
            "game_duration_enabled": True,
            "target_turns_min": 8,
            "target_turns_max": 12,
            "duration_weight": 0.8,
            # Cost efficiency
            "cost_efficiency_enabled": True,
            "target_damage_per_mana_min": 10.0,
            "target_damage_per_mana_max": 15.0,
            "efficiency_weight": 0.6,
            # Card diversity
            "card_diversity_enabled": False,
        }


# Auto-register plugin on module import
# This ensures HearthstonePlugin is available as soon as the module loads
_hearthstone_plugin = HearthstonePlugin()
PluginRegistry.register(_hearthstone_plugin)
PluginRegistry.set_default("hearthstone")
