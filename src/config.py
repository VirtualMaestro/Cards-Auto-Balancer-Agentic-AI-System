"""Centralized configuration for Card Battle Auto-Balancer.

This module contains all application constants and configuration settings
in one place for easy maintenance and modification.
"""

import os
from typing import Literal

# =============================================================================
# LangGraph Agent Settings
# =============================================================================

# Recursion limit for LangGraph execution
# This is a safety net to prevent infinite loops. Set high enough to handle
# all realistic scenarios. The agent's own stopping conditions (max_iterations,
# convergence) control actual iteration count.
RECURSION_LIMIT: int = 400

# Maximum iterations limits for UI
ITERATIONS_MIN: int = 3  # Minimum iterations user can select
ITERATIONS_MAX: int = 100  # Maximum iterations user can select
ITERATIONS_DEFAULT: int = 50  # Default number of iterations (keep at 50 until oscillation is proven fixed)


# Convergence detection thresholds
CONVERGENCE_FITNESS_THRESHOLD: float = 0.99  # MINIMUM fitness required before plateau detection can trigger early stopping
CONVERGENCE_STABLE_ITERATIONS: int = 3       # Iterations with stable fitness for convergence
CONVERGENCE_FITNESS_RANGE: float = 0.02      # Max fitness range to consider "converged" (2% allows for Monte Carlo noise)
PLATEAU_FITNESS_THRESHOLD: float = 0.85      # Fitness for plateau detection
PLATEAU_VARIANCE_THRESHOLD: float = 0.02     # Variance threshold for plateau

# Enhanced plateau detection (multi-agent orchestrator)
PLATEAU_FITNESS_VARIATION_THRESHOLD: float = 0.02  # Fitness variation < 2% triggers plateau detection (relaxed from 0.01 to account for Monte Carlo noise)
PLATEAU_ITERATION_THRESHOLD: float = 0.8           # Stop on plateau after 80% of max iterations used
PLATEAU_WINDOW_SIZE: int = 5                        # Number of recent fitness scores to check for plateau (increased from 3 for more stable signal)

# Multi-agent proposal evaluation
# Number of simulations to evaluate each agent proposal
# Can be overridden via PROPOSAL_EVALUATION_SIMULATIONS environment variable
# Recommended values:
#   - 2000: Production (AWS App Runner, Render Starter+) - excellent accuracy
#   - 1000: Development/testing - good accuracy, faster
#   - 500: Free tier (Render free 512MB) - acceptable accuracy, memory-efficient
PROPOSAL_EVALUATION_SIMULATIONS: int = int(os.getenv(
    "PROPOSAL_EVALUATION_SIMULATIONS",
    "2000"  # Default for production
))


# =============================================================================
# LLM (OpenAI) Settings
# =============================================================================

# Model configuration
LLM_MODEL: str = "gpt-6-luna"  # OpenAI model to use
LLM_REASONING_EFFORT: Literal["none", "low", "medium", "high"] = "low"  # Higher = more reasoning tokens = higher cost
LLM_MAX_RETRIES: int = 3        # Maximum retry attempts on API failures
LLM_TIMEOUT_SECONDS: float = 120.0  # LLM API timeout in seconds (2 minutes)

# Retry backoff settings
LLM_RETRY_BASE_WAIT: float = 1.0  # Base wait time for exponential backoff (seconds)

# Prompt configuration
LLM_HISTORY_MAX_ENTRIES: int = 3  # Maximum number of recent iterations to show in LLM prompt


# =============================================================================
# Simulation Engine Settings
# =============================================================================

# Deck building constants
DECK_SIZE: int = 30           # Standard deck size
MAX_DUPLICATES: int = 2       # Maximum copies of each card in deck
MIN_CARD_POOL: int = 5        # Minimum cards needed for meaningful simulation

# Game mechanics
MAX_TURNS: int = 50           # Maximum turns per game (prevents infinite games)
NUM_SIMULATIONS: int = 1000   # Number of games to simulate per matchup

# Pool size-based simulation count tuning
# Smaller pools need more simulations due to higher duplication rate
POOL_SIZE_TINY: int = 6       # ≤6 cards: extreme duplication
POOL_SIZE_SMALL: int = 8      # 7-8 cards: very high duplication
POOL_SIZE_MEDIUM: int = 12    # 9-12 cards: high duplication
POOL_SIZE_LARGE: int = 15     # 13-15 cards: medium duplication

SIMULATIONS_POOL_TINY: int = 3000      # For pools ≤6 cards
SIMULATIONS_POOL_SMALL: int = 2500     # For pools 7-8 cards
SIMULATIONS_POOL_MEDIUM: int = 2000    # For pools 9-12 cards
SIMULATIONS_POOL_LARGE: int = 1500     # For pools 13-15 cards
SIMULATIONS_POOL_STANDARD: int = 1000  # For pools 16+ cards (default)

# Simulation performance
SIMULATION_THREADS: int = 1   # Number of parallel simulation threads (future enhancement)


# =============================================================================
# Game Rules Default Values (UI Initial Values)
# =============================================================================

# HP settings
DEFAULT_STARTING_HP: int = 100  # Increased from 30 to make games last longer (target: 8-12 turns)
STARTING_HP_MIN: int = 50
STARTING_HP_MAX: int = 200
STARTING_HP_STEP: int = 5

# Mana settings
DEFAULT_STARTING_MANA: int = 1
STARTING_MANA_MIN: int = 0
STARTING_MANA_MAX: int = 10
STARTING_MANA_STEP: int = 1

DEFAULT_MAX_MANA: int = 10
MAX_MANA_MIN: int = 5
MAX_MANA_MAX: int = 20
MAX_MANA_STEP: int = 1

DEFAULT_MANA_PER_TURN: int = 1
MANA_PER_TURN_MIN: int = 0
MANA_PER_TURN_MAX: int = 3
MANA_PER_TURN_STEP: int = 1


# =============================================================================
# Balance Goals Default Values (UI Initial Values)
# =============================================================================

# Win rate goals
DEFAULT_WINRATE_MIN: int = 45  # Percentage (displayed as 45%)
DEFAULT_WINRATE_MAX: int = 55  # Percentage (displayed as 55%)
WINRATE_SLIDER_MIN: int = 40
WINRATE_SLIDER_MAX: int = 50  # For min slider
WINRATE_SLIDER_MIN_MAX: int = 50  # For max slider
WINRATE_SLIDER_MAX_MAX: int = 60  # For max slider
WINRATE_STEP: int = 1

# Game duration goals
DEFAULT_TURNS_MIN: int = 8
DEFAULT_TURNS_MAX: int = 12
TURNS_MIN_SLIDER_MIN: int = 5
TURNS_MIN_SLIDER_MAX: int = 15
TURNS_MAX_SLIDER_MIN: int = 10
TURNS_MAX_SLIDER_MAX: int = 25
TURNS_STEP: int = 1


# =============================================================================
# UI Settings
# =============================================================================

# Fallback mode default
DEFAULT_ENABLE_FALLBACK: bool = False  # Recommended: fail loudly if LLM errors occur

# Progress updates
UI_PROGRESS_UPDATE_INTERVAL: float = 0.5  # Seconds between UI updates


# =============================================================================
# Card Modification Settings
# =============================================================================

# Card parameter adjustment factors
BUFF_MODIFIER: float = 1.1   # Increase card power by 10%
NERF_MODIFIER: float = 0.9   # Decrease card power by 10%

# Archetype cost thresholds (for deck building and agent analysis)
# These define non-overlapping ranges for the three deck archetypes:
# - Aggro (1-3): Early game, fast pressure, low-cost cards
# - Midrange (4-6): Mid game, balanced tempo, medium-cost cards
# - Control (7+): Late game, powerful finishers, high-cost cards
# NOTE: These ranges align with DEFAULT_MAX_MANA=10 and target 8-12 turn games
AGGRO_MAX_COST: int = 3      # Aggro maximum cost (early game, turns 1-3)
MIDRANGE_MIN_COST: int = 4   # Midrange minimum cost (no overlap with aggro)
MIDRANGE_MAX_COST: int = 6   # Midrange maximum cost (mid game, turns 4-6)
CONTROL_MIN_COST: int = 7    # Control minimum cost (no overlap with midrange, late game turns 7+)
# Control has no maximum (uses all cards 7+ mana up to MAX_MANA=10)

# Card stat limits (for agent prompts)
# These match Hearthstone-style balance: 10-mana limit, stats scaled accordingly
# Used as guidance in agent prompts to keep LLM suggestions within reasonable bounds
STAT_MAX_COST: int = 10       # Maximum mana cost (matches DEFAULT_MAX_MANA)
STAT_MAX_DAMAGE: int = 20     # Maximum damage per card (high-cost finishers like Pyroblast)
STAT_MAX_HEALING: int = 20    # Maximum healing per card (matches damage for symmetry)
STAT_MAX_ARMOR: int = 10      # Maximum armor per card (lower cap - armor is more defensive)


# =============================================================================
# Agent Balancing Settings
# =============================================================================

# Progressive boundary system
# The agent starts conservative (50% boundary) and lowers boundaries when stuck
# to enable convergence on extreme datasets while preserving safety.
DEFAULT_MIN_RATIO: float = 0.50   # Default starting boundary (50% of original, lowers when stuck)
DEFAULT_MAX_RATIO: float = 3.0    # Max stat ratio (stays constant) - increased from 2.0 to 3.0 (+200% buff limit) to enable better win rate balance

# Outlier detection thresholds
# Used to detect and handle extreme card stats that deviate significantly from the median
OUTLIER_EXTREME_RATIO: float = 5.0          # >5x median = extreme outlier
OUTLIER_EXTREME_BOUNDARY: float = 0.05      # 5% boundary for extreme outliers
OUTLIER_MAJOR_RATIO: float = 3.0            # >3x median = major outlier
OUTLIER_MAJOR_BOUNDARY: float = 0.10        # 10% boundary for major outliers
OUTLIER_DETECTION_MIN_CARDS: int = 3        # Minimum cards needed for outlier detection
HEALING_EFFICIENCY_MULTIPLIER: float = 0.8  # Healing value multiplier for efficiency calculations

# Regression detection and rollback
REGRESSION_THRESHOLD: float = 0.05    # 5% fitness drop triggers rollback (0.05 = 5%) - lowered from 10% to catch smaller regressions


# =============================================================================
# Global Agent Analysis Thresholds
# =============================================================================

# Archetype imbalance detection
# If any archetype deviates more than 10% from 50% win rate, defer to archetype agent
GLOBAL_AGENT_ARCHETYPE_DEVIATION_THRESHOLD: float = 0.10

# Offensive vs Defensive power balance
# Ratio > 1.5x triggers warning about heavily offensive/defensive meta
GLOBAL_AGENT_POWER_RATIO_THRESHOLD: float = 1.5

# Global efficiency thresholds (power per cost)
# Based on Hearthstone design: vanilla minion = cost * 2 + 1 stats (e.g., 3-cost = 7 stats)
# Accounting for effects/spells, healthy range is ~2.0-4.0 power per mana
GLOBAL_AGENT_EFFICIENCY_MIN: float = 2.0   # Below this = low efficiency (overcosted)
GLOBAL_AGENT_EFFICIENCY_MAX: float = 4.0   # Above this = high efficiency (undercosted)


# =============================================================================
# File Paths and Data Settings
# =============================================================================

# Export directories
CSV_EXPORT_DIR: str = "outputs"   # Directory for CSV exports
REPORT_EXPORT_DIR: str = "reports"  # Directory for diagnostic reports


# =============================================================================
# Database Configuration (NEW - Day 26)
# =============================================================================

# Database type (sqlite for dev, postgresql for prod)
DATABASE_TYPE: str = "sqlite"  # Options: "sqlite", "postgresql"

# SQLite configuration
SQLITE_DB_PATH: str = "data/balancer.db"

# PostgreSQL configuration (for production)
POSTGRES_USER: str = "balancer"
POSTGRES_PASSWORD: str = ""
POSTGRES_HOST: str = "localhost"
POSTGRES_PORT: int = 5432
POSTGRES_DB: str = "card_balancer"

# Production flags (NEW - Day 26)
DEBUG: bool = False
