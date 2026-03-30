"""
Export service for CSV and diagnostic report generation.

This module provides export functionality for balanced cards and diagnostic reports,
with support for timestamp-based filename generation and various output formats.
"""

from datetime import datetime
from pathlib import Path
from typing import Any

from src import config
from src.orchestration.state import BalanceState
from src.models.card import Card
from src.utils.report_generator import generate_diagnostic_report

# Import plugins package to trigger auto-registration
import src.plugins  # noqa: F401


class ExportService:
    """Handles export functionality for balanced cards and diagnostic reports.

    This class provides static methods for exporting cards to CSV format and
    generating comprehensive diagnostic reports. All methods are designed to be
    stateless and can be used independently.

    Example:
        ```python
        # Export balanced cards to CSV
        csv_path = ExportService.export_csv(
            cards=balanced_cards,
            output_dir="outputs"
        )

        # Generate diagnostic report
        report_path = ExportService.export_diagnostic_report(
            state=final_state,
            output_dir="reports"
        )
        ```
    """

    @staticmethod
    def export_csv(
        cards: list[Card],
        filename: str | None = None,
        output_dir: str | Path | None = None,
        game_name: str = "hearthstone",
    ) -> str:
        """Export cards to CSV file using game-specific plugin.

        Args:
            cards: List of Card objects to export
            filename: Optional custom filename (without extension).
                     If None, generates timestamp-based filename.
            output_dir: Directory to save CSV file (default: from config.CSV_EXPORT_DIR)
            game_name: Game plugin to use for export format (default: "hearthstone")

        Returns:
            Absolute path to the saved CSV file

        Raises:
            CSVParseError: If CSV export fails
            ValueError: If game_name is unknown

        Example:
            ```python
            # Auto-generated filename (default Hearthstone format)
            path = ExportService.export_csv(cards)
            # Returns: "outputs/balanced_cards_2024-11-10_143022.csv"

            # Custom filename with specific game
            path = ExportService.export_csv(
                cards,
                filename="final_cards",
                game_name="hearthstone"
            )
            # Returns: "outputs/final_cards.csv"
            ```
        """
        # Use config default if not specified
        if output_dir is None:
            output_dir = config.CSV_EXPORT_DIR

        # Create output directory if it doesn't exist
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        # Generate filename if not provided
        if filename is None:
            filename = ExportService.generate_timestamped_filename(
                prefix="balanced_cards",
                extension="csv"
            )
        elif not filename.endswith(".csv"):
            filename = f"{filename}.csv"

        # Full file path
        filepath = output_path / filename

        # Get plugin and export using game-specific format
        from src.plugins.registry import PluginRegistry

        try:
            plugin = PluginRegistry.get(game_name)
            csv_content = plugin.export_cards(cards)

            # Write to file
            with open(filepath, "w", encoding="utf-8", newline="") as f:
                f.write(csv_content)

        except KeyError as e:
            from src.utils.csv_parser import CSVParseError

            available = [g["game_id"] for g in PluginRegistry.list_games()]
            raise CSVParseError(
                f"Unknown game '{game_name}'. Available: {available}"
            ) from e
        except Exception as e:
            from src.utils.csv_parser import CSVParseError

            raise CSVParseError(f"Error exporting CSV: {e}") from e

        return str(filepath.absolute())

    @staticmethod
    def export_diagnostic_report(
        state: BalanceState,
        filename: str | None = None,
        output_dir: str | Path | None = None,
    ) -> str:
        """Generate and save diagnostic report.

        Args:
            state: Final BalanceState after balancing session
            filename: Optional custom filename (without extension).
                     If None, generates timestamp-based filename.
            output_dir: Directory to save report (default: from config.REPORT_EXPORT_DIR)

        Returns:
            Absolute path to the saved report file

        Raises:
            IOError: If report generation or file writing fails

        Example:
            ```python
            # Auto-generated filename
            path = ExportService.export_diagnostic_report(state)
            # Returns: "reports/diagnostic_report_2024-11-10_143022.md"

            # Custom filename
            path = ExportService.export_diagnostic_report(state, filename="session_001_report")
            # Returns: "reports/session_001_report.md"
            ```
        """
        # Use config default if not specified
        if output_dir is None:
            output_dir = config.REPORT_EXPORT_DIR

        # Create output directory if it doesn't exist
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        # Generate filename if not provided
        if filename is None:
            filename = ExportService.generate_timestamped_filename(
                prefix="diagnostic_report",
                extension="md"
            )
        elif not filename.endswith(".md"):
            filename = f"{filename}.md"

        # Full file path
        filepath = output_path / filename

        # Generate report content
        report_content = generate_diagnostic_report(state)

        # Save report to file
        try:
            with open(filepath, "w", encoding="utf-8") as f:
                f.write(report_content)
        except Exception as e:
            raise IOError(f"Failed to write diagnostic report: {e}")

        return str(filepath.absolute())

    @staticmethod
    def generate_timestamped_filename(prefix: str, extension: str) -> str:
        """Generate filename with timestamp.

        Args:
            prefix: Filename prefix (e.g., "balanced_cards", "session_report")
            extension: File extension without dot (e.g., "csv", "md", "json")

        Returns:
            Filename with timestamp in format: "{prefix}_YYYY-MM-DD_HHMMSS.{extension}"

        Example:
            ```python
            filename = ExportService.generate_timestamped_filename("session", "csv")
            # Returns: "session_2024-11-10_143022.csv"
            ```
        """
        timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        return f"{prefix}_{timestamp}.{extension}"

    @staticmethod
    def export_state_to_dict(state: BalanceState) -> dict[str, Any]:
        """Convert BalanceState to dictionary for JSON export or API responses.

        Args:
            state: BalanceState to convert

        Returns:
            Dictionary representation of the state

        Note:
            This method prepares state data for serialization. Cards are converted
            to dictionaries using their model_dump() method.
        """
        return {
            "iteration": state.iteration,
            "max_iterations": state.max_iterations,
            "fitness_score": state.fitness_score,
            "converged": state.converged,
            "current_cards": [card.model_dump() for card in state.current_cards],
            "original_cards": [card.model_dump() for card in state.original_cards],
            "current_metrics": state.current_metrics,
            "game_config": state.game_config.model_dump(),
            "balance_goals": state.balance_goals.model_dump(),
            "history": state.history,
            "best_checkpoint_fitness": state.best_checkpoint_fitness,
            "current_min_ratio": state.current_min_ratio,
            "current_max_ratio": state.current_max_ratio,
        }
