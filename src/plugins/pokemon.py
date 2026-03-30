"""Pokemon Trading Card Game (TCG) plugin stub for card balancing system.

This module provides a STUB implementation showing how to create a plugin for Pokemon TCG.
This is NOT a complete implementation - it shows the structure and what needs to be done.

NOTE: This plugin is NOT registered by default. To use it, uncomment the registration
at the bottom of this file.

Pokemon TCG-Specific Features to Implement:
- Energy types (Grass, Fire, Water, Lightning, Psychic, Fighting, Darkness, Metal, Fairy, Colorless)
- Pokemon cards with HP, attacks, weaknesses, resistances, retreat cost
- Trainer cards (Item, Supporter, Stadium)
- Energy cards
- Evolution stages (Basic, Stage 1, Stage 2)
- Prize card system (6 prizes, take one when you knock out opponent's Pokemon)
- Bench system (up to 5 Pokemon on bench)
- Active Pokemon mechanics
"""

from typing import Any

from src.models.card import Card

# Commented out to prevent auto-registration
# from src.plugins.registry import PluginRegistry


class PokemonPlugin:
    """Pokemon Trading Card Game plugin (STUB).

    This is a stub implementation showing the structure needed for a Pokemon TCG plugin.
    Each method includes comments explaining what needs to be implemented.

    CSV Format (Example - needs to be defined for Pokemon):
        card_name,card_type,hp,energy_type,attack_name,attack_cost,attack_damage,weakness,resistance,retreat_cost
        Charizard,Pokemon,120,Fire,Fire Blast,{Fire}{Fire}{Colorless}{Colorless},120,Water x2,,{Colorless}{Colorless}
        Professor Oak,Trainer - Supporter,,,,,,,,,Draw 7 cards
        Fire Energy,Energy - Basic,,Fire,,,,,,

    Validation Rules (Pokemon TCG-specific):
        - Pokemon cards must have HP (typically 30-340)
        - Pokemon must have energy type (Grass, Fire, Water, etc.)
        - Attacks must have valid energy costs
        - Weakness/Resistance must be valid types with multipliers (e.g., Water x2, Fighting -20)
        - Retreat cost must be 0-4 colorless energy
        - Trainer cards cannot have HP or attacks
        - Energy cards have special rules

    Key Differences from Hearthstone:
        - Pokemon uses Energy cards vs. Hearthstone's auto-mana system
        - Pokemon have HP (printed on card) vs. Hearthstone minions have persistent armor
        - Prize card system (win condition: take all 6 prizes)
        - Bench system (5 benched Pokemon + 1 active)
        - Evolution mechanics (Basic -> Stage 1 -> Stage 2)
        - Weakness/Resistance system
        - Three card types: Pokemon, Trainer, Energy
    """

    game_id = "pokemon"
    game_name = "Pokemon Trading Card Game"

    def parse_cards(self, file_content: str) -> list[Card]:
        """Parse Pokemon TCG card format to Card objects.

        TODO: Implement Pokemon TCG-specific CSV parsing

        Implementation Steps:
        1. Define CSV format for Pokemon cards
           - Pokemon cards: HP, energy type, attacks, weakness, resistance, retreat cost
           - Trainer cards: Effect text, card subtype (Item, Supporter, Stadium)
           - Energy cards: Basic or Special, energy type, special effects
        2. Parse energy costs (e.g., "{Fire}{Fire}{Colorless}" -> 2 Fire + 1 Colorless)
        3. Parse attacks with damage and effects
        4. Parse weakness/resistance (e.g., "Water x2", "Fighting -20")
        5. Parse retreat cost (colorless energy count)
        6. Map to Card model (may need to extend Card model for Pokemon-specific fields)

        Example Pokemon CSV:
            card_name,card_type,hp,energy_type,attack1_name,attack1_cost,attack1_damage,weakness,resistance,retreat_cost
            Charizard,Pokemon,120,Fire,Flamethrower,{Fire}{Fire}{Colorless},80,Water x2,,{Colorless}{Colorless}
            Professor Oak,Trainer - Supporter,,,,,,,,,
            Fire Energy,Energy - Basic,,Fire,,,,,,

        Args:
            file_content: CSV content as string

        Returns:
            List of Card objects

        Raises:
            ValueError: If CSV is malformed or contains invalid Pokemon TCG data
        """
        raise NotImplementedError(
            "PokemonPlugin.parse_cards() is a stub. "
            "Implement Pokemon TCG-specific CSV parsing here. "
            "See HearthstonePlugin.parse_cards() for reference implementation."
        )

    def export_cards(self, cards: list[Card]) -> str:
        """Export Card objects to Pokemon TCG CSV format.

        TODO: Implement Pokemon TCG-specific CSV export

        Implementation Steps:
        1. Map Card fields back to Pokemon format
        2. Format energy costs (convert internal representation to {Fire}{Fire} format)
        3. Format attacks with damage and effects
        4. Format weakness/resistance (e.g., "Water x2")
        5. Format retreat cost
        6. Write CSV with Pokemon-specific columns

        Args:
            cards: List of Card objects to export

        Returns:
            CSV-formatted string

        Raises:
            NotImplementedError: This is a stub
        """
        raise NotImplementedError(
            "PokemonPlugin.export_cards() is a stub. "
            "Implement Pokemon TCG-specific CSV export here. "
            "See HearthstonePlugin.export_cards() for reference implementation."
        )

    def validate_card(self, card: Card) -> tuple[bool, str | None]:
        """Validate Pokemon TCG card constraints.

        TODO: Implement Pokemon TCG-specific validation rules

        Pokemon TCG Validation Rules:
        - Card name must not be empty
        - Pokemon cards:
          * Must have HP (typically 30-340)
          * Must have energy type (Grass, Fire, Water, Lightning, Psychic, Fighting, Darkness, Metal, Fairy, Colorless)
          * Can have 0-4 attacks
          * Weakness/Resistance must be valid types with correct multipliers
          * Retreat cost must be 0-4 colorless energy
          * Evolution stage must be valid (Basic, Stage 1, Stage 2, EX, GX, V, VMAX, etc.)
        - Trainer cards:
          * Cannot have HP, attacks, or energy type
          * Must have valid subtype (Item, Supporter, Stadium)
          * Must have effect text
        - Energy cards:
          * Must specify if Basic or Special
          * Basic energy provides 1 energy of its type
          * Special energy may have additional effects

        Example Validations:
            - Charizard (Pokemon, 120 HP, Fire type) - Valid
            - Professor Oak (Trainer - Supporter) - Valid
            - Fire Energy (Energy - Basic) - Valid
            - Invalid Pokemon (no HP) - Invalid
            - Invalid Trainer (has attacks) - Invalid

        Args:
            card: Card object to validate

        Returns:
            Tuple of (is_valid, error_message). error_message is None if valid.

        Raises:
            NotImplementedError: This is a stub
        """
        raise NotImplementedError(
            "PokemonPlugin.validate_card() is a stub. "
            "Implement Pokemon TCG-specific validation here. "
            "See HearthstonePlugin.validate_card() for reference implementation."
        )

    def get_default_rules(self) -> dict[str, Any]:
        """Get Pokemon TCG default game configuration.

        TODO: Implement Pokemon TCG-specific default rules

        Pokemon TCG Default Rules:
        - Turn-based gameplay (draw, attach energy, evolve, attack, etc.)
        - Starting hand: 7 cards (mulligan if no Basic Pokemon)
        - Deck size: 60 cards
        - Prize cards: 6 (take one when you knock out opponent's Pokemon)
        - Bench size: 5 Pokemon maximum (plus 1 active)
        - Energy attachment: 1 per turn (unless card effect says otherwise)
        - Evolution: Cannot evolve on first turn or turn Pokemon was played
        - Weakness/Resistance: Apply after damage calculation
        - Win conditions:
          * Take all 6 prize cards
          * Knock out all opponent's Pokemon (no active Pokemon)
          * Opponent cannot draw a card (deck out)

        Returns:
            Dict compatible with GameConfig(**dict)

        Note:
            The current GameConfig model is designed for Hearthstone.
            You may need to extend it or create Pokemon TCG-specific config fields.

        Example:
            {
                "game_type": "turn_based",
                "starting_hp": 0,  # Pokemon have individual HP on cards
                "deck_size": 60,
                "prize_cards": 6,
                "bench_size": 5,
                "energy_per_turn": 1,
                "evolution_rules": "once_per_turn_not_first_turn",
                "win_condition": "all_prizes_or_knockout_all",
                # ... Pokemon TCG-specific fields
            }

        Raises:
            NotImplementedError: This is a stub
        """
        raise NotImplementedError(
            "PokemonPlugin.get_default_rules() is a stub. "
            "Implement Pokemon TCG-specific default rules here. "
            "See HearthstonePlugin.get_default_rules() for reference implementation."
        )

    def get_default_goals(self) -> dict[str, Any]:
        """Get Pokemon TCG default balance goals.

        TODO: Implement Pokemon TCG-specific balance goals

        Pokemon TCG Default Goals (suggested):
        - Deck winrates: 45-55% (balanced matchups)
        - Game duration: 8-12 turns (typical Pokemon TCG game length)
        - Energy curve balance (attacks distributed across energy costs)
        - Evolution balance (Basic, Stage 1, Stage 2 distribution)
        - Prize race balance (KO valuable Pokemon vs. weak Pokemon)
        - Energy type balance (multicolor decks should have balanced energy)
        - Bench pressure (ability to threaten benched Pokemon)

        IMPORTANT: Must match BalanceGoals model schema:
        - deck_winrate_enabled, target_winrate_min, target_winrate_max, winrate_weight
        - game_duration_enabled, target_turns_min, target_turns_max, duration_weight
        - cost_efficiency_enabled, target_damage_per_mana_min, target_damage_per_mana_max, efficiency_weight
        - card_diversity_enabled

        Returns:
            Dict compatible with BalanceGoals(**dict)

        Example:
            {
                "deck_winrate_enabled": True,
                "target_winrate_min": 0.45,
                "target_winrate_max": 0.55,
                "winrate_weight": 1.0,
                "game_duration_enabled": True,
                "target_turns_min": 8,
                "target_turns_max": 12,
                "duration_weight": 0.8,
                "cost_efficiency_enabled": True,
                "target_damage_per_mana_min": 20.0,  # Pokemon damage is typically higher
                "target_damage_per_mana_max": 40.0,
                "efficiency_weight": 0.6,
                "card_diversity_enabled": True,
            }

        Raises:
            NotImplementedError: This is a stub
        """
        raise NotImplementedError(
            "PokemonPlugin.get_default_goals() is a stub. "
            "Implement Pokemon TCG-specific balance goals here. "
            "See HearthstonePlugin.get_default_goals() for reference implementation."
        )


# ============================================================================
# Plugin Registration (COMMENTED OUT)
# ============================================================================
# To activate this plugin, uncomment the following lines:
#
# _pokemon_plugin = PokemonPlugin()
# PluginRegistry.register(_pokemon_plugin)
#
# WARNING: Do NOT set Pokemon as default until all methods are implemented!
# The system will crash if you try to use an unimplemented stub.
#
# After implementation is complete, you can add:
# PluginRegistry.set_default("pokemon")  # Only after full implementation
# ============================================================================


# ============================================================================
# Implementation Checklist
# ============================================================================
# Before activating this plugin, ensure you've implemented:
#
# [ ] parse_cards() - Parse Pokemon TCG CSV format
# [ ] export_cards() - Export to Pokemon TCG CSV format
# [ ] validate_card() - Pokemon TCG-specific validation
# [ ] get_default_rules() - Pokemon TCG game rules
# [ ] get_default_goals() - Pokemon TCG balance goals
# [ ] Unit tests (see tests/unit/test_plugins/test_hearthstone_plugin.py for examples)
# [ ] Integration tests
# [ ] Extend Card model if needed (for Pokemon-specific fields like HP, attacks, weakness)
# [ ] Extend GameConfig if needed (for Pokemon-specific rules like prize cards, bench size)
# [ ] Documentation for Pokemon TCG-specific features
#
# See docs/plugins/PLUGIN_DEVELOPMENT.md for detailed implementation guide.
# ============================================================================
