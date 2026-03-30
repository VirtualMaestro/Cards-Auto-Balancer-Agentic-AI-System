"""Plugin system for multi-game support.

This module provides a plugin architecture allowing the card balancing system
to support multiple card games (Hearthstone, MTG, Pokemon, etc.).

Key components:
- GamePlugin: Protocol defining the plugin interface
- PluginRegistry: Global registry for managing plugins
- HearthstonePlugin: Reference implementation for Hearthstone

Example usage:
    from src.plugins import PluginRegistry

    # Get default plugin (Hearthstone)
    plugin = PluginRegistry.get_default()

    # Parse cards using plugin
    cards = plugin.parse_cards(file_content)

    # Export cards using plugin
    csv_content = plugin.export_cards(cards)
"""

from src.plugins.protocol import GamePlugin
from src.plugins.registry import PluginRegistry

# Import HearthstonePlugin to trigger auto-registration
# This ensures the plugin is available as soon as the package is imported
import src.plugins.hearthstone  # noqa: F401

__all__ = ["GamePlugin", "PluginRegistry"]
