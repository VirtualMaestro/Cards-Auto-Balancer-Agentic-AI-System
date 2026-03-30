"""GamePlugin Protocol for multi-game support.

This module defines the Protocol interface that all game plugins must implement
to be compatible with the card balancing system.
"""

from typing import Any, Protocol

from src.models.card import Card


class GamePlugin(Protocol):
    """Protocol for game-specific plugins.

    All plugins must implement these methods and attributes to be compatible
    with the card balancing system.

    Attributes:
        game_id: Unique identifier for the game (e.g., "hearthstone", "mtg", "pokemon")
        game_name: Human-readable game name (e.g., "Hearthstone", "Magic: The Gathering")

    Example:
        class HearthstonePlugin:
            game_id = "hearthstone"
            game_name = "Hearthstone"

            def parse_cards(self, file_content: str) -> list[Card]:
                # Parse Hearthstone CSV format
                ...

            def export_cards(self, cards: list[Card]) -> str:
                # Export to Hearthstone CSV format
                ...

            # ... implement other methods
    """

    game_id: str
    game_name: str

    def parse_cards(self, file_content: str) -> list[Card]:
        """Parse game-specific file format to Card objects.

        This method converts a game-specific file format (CSV, JSON, etc.) into
        a list of Card objects that the balancing system can work with.

        Args:
            file_content: Raw file content as string

        Returns:
            List of Card objects parsed from the file

        Raises:
            ValueError: If parsing fails due to invalid format or data

        Example:
            plugin = HearthstonePlugin()
            with open("cards.csv") as f:
                cards = plugin.parse_cards(f.read())
        """
        ...

    def export_cards(self, cards: list[Card]) -> str:
        """Export Card objects to game-specific format.

        This method converts a list of Card objects back to the game-specific
        file format for saving or exporting.

        Args:
            cards: List of Card objects to export

        Returns:
            Formatted string (CSV, JSON, etc.) ready to write to file

        Example:
            plugin = HearthstonePlugin()
            csv_content = plugin.export_cards(balanced_cards)
            with open("balanced_cards.csv", "w") as f:
                f.write(csv_content)
        """
        ...

    def validate_card(self, card: Card) -> tuple[bool, str | None]:
        """Validate card parameters for this game.

        This method checks if a Card object meets the game-specific constraints
        (e.g., cost ranges, valid card types, spell/minion rules).

        Args:
            card: Card object to validate

        Returns:
            Tuple of (is_valid, error_message). error_message is None if valid,
            or a descriptive string explaining what validation failed.

        Example:
            plugin = HearthstonePlugin()
            is_valid, error = plugin.validate_card(card)
            if not is_valid:
                print(f"Invalid card: {error}")
        """
        ...

    def get_default_rules(self) -> dict[str, Any]:
        """Get default game configuration.

        Returns a dictionary of default game rules that can be used to construct
        a GameConfig object. The dictionary must contain all required fields for
        the GameConfig model.

        Returns:
            Dict compatible with GameConfig constructor

        Example:
            plugin = HearthstonePlugin()
            rules_dict = plugin.get_default_rules()
            game_config = GameConfig(**rules_dict)
        """
        ...

    def get_default_goals(self) -> dict[str, Any]:
        """Get default balance goals.

        Returns a dictionary of default balance goals that can be used to construct
        a BalanceGoals object. The dictionary must contain all required fields for
        the BalanceGoals model.

        IMPORTANT: Must match the exact schema of BalanceGoals model:
        - deck_winrate_enabled, target_winrate_min, target_winrate_max, winrate_weight
        - game_duration_enabled, target_turns_min, target_turns_max, duration_weight
        - cost_efficiency_enabled, target_damage_per_mana_min, target_damage_per_mana_max, efficiency_weight
        - card_diversity_enabled

        Returns:
            Dict compatible with BalanceGoals constructor

        Example:
            plugin = HearthstonePlugin()
            goals_dict = plugin.get_default_goals()
            balance_goals = BalanceGoals(**goals_dict)
        """
        ...
