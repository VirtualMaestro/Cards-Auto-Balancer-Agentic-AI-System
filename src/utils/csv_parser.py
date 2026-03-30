"""CSV parser for loading card data.

This module provides functionality to load card definitions from CSV files
with support for pipe-separated effects and validation.

BACKWARD COMPATIBILITY: This module now uses the plugin system internally
but maintains the same API as before. All existing code continues to work
without modification.
"""

from pathlib import Path

from src.models.card import Card
from src.plugins.registry import PluginRegistry

# Import plugins package to trigger auto-registration
import src.plugins  # noqa: F401


class CSVParseError(Exception):
    """Raised when CSV parsing fails.

    This exception is raised when CSV parsing or validation fails,
    providing a user-friendly error message.
    """

    pass


def load_cards_from_csv(filepath: str | Path) -> list[Card]:
    """Load cards from CSV file with pipe-separated effects.

    BACKWARD COMPATIBLE: This function now uses the plugin system internally
    (HearthstonePlugin by default) but maintains the exact same signature and
    behavior as before.

    Args:
        filepath: Path to CSV file containing card data

    Returns:
        List of Card objects

    Raises:
        CSVParseError: If CSV is malformed or contains invalid data
        FileNotFoundError: If CSV file doesn't exist

    CSV Format:
        card_name,cost,damage,healing,armor,card_type,effects
        Fireball,3,40,0,0,spell,
        Tank,4,10,0,50,minion,taunt
        Pyromancer,5,30,0,30,minion,burn_3|taunt

    Notes:
        - Effects are pipe-separated (e.g., "burn_3|taunt")
        - Empty effects field is allowed
        - All numeric fields default to 0 if not provided

    Example:
        cards = load_cards_from_csv("examples/sample_cards.csv")
        for card in cards:
            print(card.name, card.cost, card.damage)
    """
    filepath = Path(filepath)

    # Check file exists
    if not filepath.exists():
        raise FileNotFoundError(f"CSV file not found: {filepath}")

    try:
        # Read file content
        with open(filepath, "r", encoding="utf-8") as f:
            file_content = f.read()

        # Use default plugin (Hearthstone for backward compatibility)
        # This ensures existing code works without modification
        plugin = PluginRegistry.get_default()
        cards = plugin.parse_cards(file_content)

        return cards

    except ValueError as e:
        # Convert plugin ValueError to CSVParseError for backward compatibility
        raise CSVParseError(str(e))
    except Exception as e:
        # Catch any other errors and wrap in CSVParseError
        raise CSVParseError(f"Error loading cards: {e}")


def save_cards_to_csv(cards: list[Card], filepath: str | Path) -> None:
    """Save cards to CSV file.

    BACKWARD COMPATIBLE: This function now uses the plugin system internally
    (HearthstonePlugin by default) but maintains the exact same signature and
    behavior as before.

    Args:
        cards: List of Card objects to save
        filepath: Path to output CSV file

    Raises:
        CSVParseError: If saving fails

    Example:
        save_cards_to_csv(balanced_cards, "output/balanced_cards.csv")
    """
    filepath = Path(filepath)

    try:
        # Use default plugin (Hearthstone for backward compatibility)
        # This ensures existing code works without modification
        plugin = PluginRegistry.get_default()
        csv_content = plugin.export_cards(cards)

        # Write to file
        with open(filepath, "w", encoding="utf-8", newline="") as f:
            f.write(csv_content)

    except Exception as e:
        # Wrap any errors in CSVParseError for backward compatibility
        raise CSVParseError(f"Error saving CSV: {e}")


# Backward compatibility note:
# The _validate_card() function has been removed because validation is now
# handled by the plugin's validate_card() method. This internal function
# was never part of the public API, so removing it doesn't break compatibility.
