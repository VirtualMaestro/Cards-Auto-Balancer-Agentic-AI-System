"""PluginRegistry for managing game plugins.

This module provides a global registry for registering and retrieving game plugins.
"""

from typing import Any


class PluginRegistry:
    """Global registry for game plugins.

    This class manages the registration and retrieval of game plugins. Plugins
    are registered by their game_id and can be retrieved later for use.

    Example:
        # Register a plugin
        plugin = HearthstonePlugin()
        PluginRegistry.register(plugin)

        # Set default plugin
        PluginRegistry.set_default("hearthstone")

        # Get plugin by ID
        plugin = PluginRegistry.get("hearthstone")

        # Get default plugin
        default_plugin = PluginRegistry.get_default()

        # List all games
        games = PluginRegistry.list_games()
    """

    _plugins: dict[str, Any] = {}
    _default_game: str | None = None

    @classmethod
    def register(cls, plugin: Any) -> None:
        """Register a game plugin.

        Registers a plugin instance in the global registry. The plugin must
        implement the GamePlugin protocol (have game_id and game_name attributes).

        Args:
            plugin: Plugin instance implementing GamePlugin protocol

        Raises:
            ValueError: If plugin missing required attributes or game_id already registered

        Example:
            plugin = HearthstonePlugin()
            PluginRegistry.register(plugin)
        """
        # Validate plugin has required attributes
        if not hasattr(plugin, "game_id"):
            raise ValueError("Plugin must have 'game_id' attribute")
        if not hasattr(plugin, "game_name"):
            raise ValueError("Plugin must have 'game_name' attribute")

        game_id = plugin.game_id

        # Check for duplicate registration
        if game_id in cls._plugins:
            raise ValueError(
                f"Plugin '{game_id}' already registered. "
                f"Use a different game_id or unregister the existing plugin first."
            )

        cls._plugins[game_id] = plugin

    @classmethod
    def get(cls, game_id: str) -> Any:
        """Get plugin by game_id.

        Retrieves a registered plugin by its game_id identifier.

        Args:
            game_id: Game identifier (e.g., "hearthstone", "mtg")

        Returns:
            Plugin instance

        Raises:
            KeyError: If game_id not found in registry

        Example:
            plugin = PluginRegistry.get("hearthstone")
            cards = plugin.parse_cards(file_content)
        """
        if game_id not in cls._plugins:
            available = list(cls._plugins.keys())
            raise KeyError(
                f"Plugin '{game_id}' not found. "
                f"Available plugins: {available if available else 'none'}"
            )

        return cls._plugins[game_id]

    @classmethod
    def get_default(cls) -> Any:
        """Get default plugin.

        Retrieves the plugin that has been set as the default. This is typically
        used for backward compatibility (e.g., Hearthstone as default).

        Returns:
            Default plugin instance

        Raises:
            RuntimeError: If no default plugin has been set

        Example:
            plugin = PluginRegistry.get_default()
            cards = plugin.parse_cards(file_content)
        """
        if cls._default_game is None:
            raise RuntimeError(
                "No default plugin set. "
                "Call PluginRegistry.set_default(game_id) first."
            )

        return cls.get(cls._default_game)

    @classmethod
    def set_default(cls, game_id: str) -> None:
        """Set default plugin.

        Sets a registered plugin as the default. This is used for backward
        compatibility - code that doesn't specify a game_id will use the default.

        Args:
            game_id: Game identifier of the plugin to set as default

        Raises:
            KeyError: If game_id not found in registry

        Example:
            PluginRegistry.set_default("hearthstone")
        """
        if game_id not in cls._plugins:
            available = list(cls._plugins.keys())
            raise KeyError(
                f"Cannot set default: plugin '{game_id}' not registered. "
                f"Available plugins: {available if available else 'none'}"
            )

        cls._default_game = game_id

    @classmethod
    def list_games(cls) -> list[dict[str, str]]:
        """List all registered games.

        Returns a list of all registered games with their IDs and names.

        Returns:
            List of dicts with 'game_id' and 'game_name' keys

        Example:
            games = PluginRegistry.list_games()
            # [{"game_id": "hearthstone", "game_name": "Hearthstone"}]

            for game in games:
                print(f"{game['game_name']} ({game['game_id']})")
        """
        return [
            {"game_id": plugin.game_id, "game_name": plugin.game_name}
            for plugin in cls._plugins.values()
        ]

    @classmethod
    def clear(cls) -> None:
        """Clear all registered plugins.

        Removes all plugins from the registry. Useful for testing.

        Warning:
            This will break any code that relies on registered plugins.
            Only use this in tests or during system reconfiguration.
        """
        cls._plugins.clear()
        cls._default_game = None

    @classmethod
    def is_registered(cls, game_id: str) -> bool:
        """Check if a plugin is registered.

        Args:
            game_id: Game identifier to check

        Returns:
            True if plugin is registered, False otherwise

        Example:
            if PluginRegistry.is_registered("hearthstone"):
                plugin = PluginRegistry.get("hearthstone")
        """
        return game_id in cls._plugins
