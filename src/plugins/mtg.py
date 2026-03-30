"""Magic: The Gathering (MTG) plugin stub for card balancing system.

This module provides a STUB implementation showing how to create a plugin for MTG.
This is NOT a complete implementation - it shows the structure and what needs to be done.

NOTE: This plugin is NOT registered by default. To use it, uncomment the registration
at the bottom of this file.

MTG-Specific Features to Implement:
- 5 color system (White, Blue, Black, Red, Green) + Colorless
- Multiple card types (Creature, Instant, Sorcery, Enchantment, Artifact, Planeswalker, Land)
- Mana costs with colored mana requirements (e.g., {2}{U}{U})
- Power/Toughness for creatures
- Life total: 20
- Keywords: Flying, Trample, Lifelink, First Strike, Haste, etc.
- Multiple formats (Standard, Modern, Commander)
"""

from typing import Any

from src.models.card import Card

# Commented out to prevent auto-registration
# from src.plugins.registry import PluginRegistry


class MTGPlugin:
    """Magic: The Gathering card game plugin (STUB).

    This is a stub implementation showing the structure needed for an MTG plugin.
    Each method includes comments explaining what needs to be implemented.

    CSV Format (Example - needs to be defined for MTG):
        card_name,mana_cost,color,card_type,power,toughness,keywords,rules_text
        Lightning Bolt,{R},Red,Instant,0,0,,Deal 3 damage to any target
        Serra Angel,{3}{W}{W},White,Creature,4,4,Flying|Vigilance,
        Black Lotus,{0},Colorless,Artifact,0,0,,{T} Sacrifice: Add three mana of any one color

    Validation Rules (MTG-specific):
        - Mana cost must be valid MTG format (e.g., {2}{U}{U})
        - Color must be one of: White, Blue, Black, Red, Green, Colorless, Multicolor
        - Card types: Creature, Instant, Sorcery, Enchantment, Artifact, Planeswalker, Land
        - Creatures must have power/toughness (e.g., 3/3)
        - Non-creatures cannot have power/toughness
        - Keywords must be valid MTG keywords

    Key Differences from Hearthstone:
        - MTG uses colored mana (WUBRG) vs. Hearthstone's single mana pool
        - Creatures have power/toughness vs. Hearthstone's damage/armor
        - MTG has multiple card types vs. Hearthstone's spell/minion
        - MTG has instant-speed interaction
        - MTG has a graveyard and exile zones
    """

    game_id = "mtg"
    game_name = "Magic: The Gathering"

    def parse_cards(self, file_content: str) -> list[Card]:
        """Parse MTG card format to Card objects.

        TODO: Implement MTG-specific CSV parsing

        Implementation Steps:
        1. Define CSV format for MTG cards (columns for mana cost, color, power/toughness, etc.)
        2. Parse mana cost string (e.g., "{2}{U}{U}" -> cost=4, color requirements)
        3. Extract power/toughness for creatures (e.g., "3/3")
        4. Parse MTG keywords (Flying, Trample, etc.)
        5. Map to Card model (may need to extend Card model for MTG-specific fields)

        Example MTG CSV:
            card_name,mana_cost,color,card_type,power,toughness,keywords,rules_text
            Lightning Bolt,{R},Red,Instant,0,0,,Deal 3 damage to any target
            Serra Angel,{3}{W}{W},White,Creature,4,4,Flying|Vigilance,

        Args:
            file_content: CSV content as string

        Returns:
            List of Card objects

        Raises:
            ValueError: If CSV is malformed or contains invalid MTG data
        """
        raise NotImplementedError(
            "MTGPlugin.parse_cards() is a stub. "
            "Implement MTG-specific CSV parsing here. "
            "See HearthstonePlugin.parse_cards() for reference implementation."
        )

    def export_cards(self, cards: list[Card]) -> str:
        """Export Card objects to MTG CSV format.

        TODO: Implement MTG-specific CSV export

        Implementation Steps:
        1. Map Card fields back to MTG format
        2. Format mana cost (convert internal representation to {2}{U}{U} format)
        3. Format power/toughness for creatures (e.g., "3/3")
        4. Join keywords with pipe separator (same as Hearthstone)
        5. Write CSV with MTG-specific columns

        Args:
            cards: List of Card objects to export

        Returns:
            CSV-formatted string

        Raises:
            NotImplementedError: This is a stub
        """
        raise NotImplementedError(
            "MTGPlugin.export_cards() is a stub. "
            "Implement MTG-specific CSV export here. "
            "See HearthstonePlugin.export_cards() for reference implementation."
        )

    def validate_card(self, card: Card) -> tuple[bool, str | None]:
        """Validate MTG card constraints.

        TODO: Implement MTG-specific validation rules

        MTG Validation Rules:
        - Card name must not be empty
        - Mana cost must be valid MTG format (e.g., {2}{U}{U})
        - Color must be valid: White, Blue, Black, Red, Green, Colorless, or Multicolor
        - Card type must be valid: Creature, Instant, Sorcery, Enchantment, Artifact, Planeswalker, Land
        - Creatures must have power/toughness (both >= 0)
        - Non-creatures cannot have power/toughness
        - Keywords must be valid MTG keywords (Flying, Trample, Lifelink, etc.)
        - Some card types have specific rules (e.g., Instants can be played at instant speed)

        Example Validations:
            - Serra Angel (Creature 4/4) - Valid
            - Lightning Bolt (Instant, no P/T) - Valid
            - Invalid Creature (no power/toughness) - Invalid
            - Instant with power/toughness - Invalid

        Args:
            card: Card object to validate

        Returns:
            Tuple of (is_valid, error_message). error_message is None if valid.

        Raises:
            NotImplementedError: This is a stub
        """
        raise NotImplementedError(
            "MTGPlugin.validate_card() is a stub. "
            "Implement MTG-specific validation here. "
            "See HearthstonePlugin.validate_card() for reference implementation."
        )

    def get_default_rules(self) -> dict[str, Any]:
        """Get MTG default game configuration.

        TODO: Implement MTG-specific default rules

        MTG Default Rules:
        - Turn-based gameplay with phases (Untap, Upkeep, Draw, Main, Combat, Main, End)
        - Starting life: 20 (Commander: 40)
        - Starting hand: 7 cards
        - Deck size: 60 cards minimum (Commander: 100)
        - Max copies: 4 per card (Commander: 1, Basic Lands: unlimited)
        - Mana system: Tap lands for colored mana
        - Multiple zones: Hand, Battlefield, Graveyard, Exile, Library

        Returns:
            Dict compatible with GameConfig(**dict)

        Note:
            The current GameConfig model is designed for Hearthstone.
            You may need to extend it or create MTG-specific config fields.

        Example:
            {
                "game_type": "turn_based",
                "starting_hp": 20,
                "starting_mana": 0,  # MTG uses lands, not auto-mana
                "max_mana": 999,  # No hard limit in MTG
                "mana_per_turn": 0,  # Mana comes from lands
                "spell_mechanics": "instant_sorcery_split",
                "creature_mechanics": "power_toughness",
                # ... MTG-specific fields
            }

        Raises:
            NotImplementedError: This is a stub
        """
        raise NotImplementedError(
            "MTGPlugin.get_default_rules() is a stub. "
            "Implement MTG-specific default rules here. "
            "See HearthstonePlugin.get_default_rules() for reference implementation."
        )

    def get_default_goals(self) -> dict[str, Any]:
        """Get MTG default balance goals.

        TODO: Implement MTG-specific balance goals

        MTG Default Goals (suggested):
        - Deck winrates: 45-55% (balanced matchups)
        - Game duration: 10-15 turns (typical MTG game length)
        - Mana curve balance (creatures/spells distributed across mana costs)
        - Color balance (multicolor decks should have balanced color requirements)
        - Card advantage (draw spells, card generation)
        - Tempo balance (early game vs. late game power level)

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
                "target_turns_min": 10,  # MTG games typically longer than Hearthstone
                "target_turns_max": 15,
                "duration_weight": 0.8,
                # ... etc.
            }

        Raises:
            NotImplementedError: This is a stub
        """
        raise NotImplementedError(
            "MTGPlugin.get_default_goals() is a stub. "
            "Implement MTG-specific balance goals here. "
            "See HearthstonePlugin.get_default_goals() for reference implementation."
        )


# ============================================================================
# Plugin Registration (COMMENTED OUT)
# ============================================================================
# To activate this plugin, uncomment the following lines:
#
# _mtg_plugin = MTGPlugin()
# PluginRegistry.register(_mtg_plugin)
#
# WARNING: Do NOT set MTG as default until all methods are implemented!
# The system will crash if you try to use an unimplemented stub.
#
# After implementation is complete, you can add:
# PluginRegistry.set_default("mtg")  # Only after full implementation
# ============================================================================


# ============================================================================
# Implementation Checklist
# ============================================================================
# Before activating this plugin, ensure you've implemented:
#
# [ ] parse_cards() - Parse MTG CSV format
# [ ] export_cards() - Export to MTG CSV format
# [ ] validate_card() - MTG-specific validation
# [ ] get_default_rules() - MTG game rules
# [ ] get_default_goals() - MTG balance goals
# [ ] Unit tests (see tests/unit/test_plugins/test_hearthstone_plugin.py for examples)
# [ ] Integration tests
# [ ] Extend Card model if needed (for MTG-specific fields)
# [ ] Extend GameConfig if needed (for MTG-specific rules)
# [ ] Documentation for MTG-specific features
#
# See docs/plugins/PLUGIN_DEVELOPMENT.md for detailed implementation guide.
# ============================================================================
