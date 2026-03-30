"""
Request and response schemas for the FastAPI REST API.

This module defines Pydantic models for API request validation and response
serialization. These schemas are separate from domain models to allow for
API versioning and flexibility.
"""

from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.models.card import CardType


# ============================================================================
# Request Schemas
# ============================================================================


class CardSchema(BaseModel):
    """Card data for API requests."""

    name: str = Field(..., description="Card name", min_length=1, max_length=100)
    cost: int = Field(..., description="Mana cost", ge=0, le=10)
    damage: int = Field(..., description="Damage value", ge=0, le=20)
    healing: int = Field(..., description="Healing value", ge=0, le=20)
    armor: int = Field(..., description="Armor value", ge=0, le=20)
    card_type: CardType = Field(..., description="Card type (spell or minion)")
    effects: str = Field(default="", description="Pipe-separated effects (e.g., 'taunt|burn_2')")

    @field_validator("card_type", mode="before")
    @classmethod
    def validate_card_type(cls, value: str | CardType) -> CardType:
        """Convert string to CardType enum for API compatibility.

        Allows API to accept string values ("spell", "minion") which are
        automatically converted to CardType enums.

        Args:
            value: Card type as string or enum

        Returns:
            CardType enum value

        Raises:
            ValueError: If the string is not a valid card type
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

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Fireball",
                "cost": 4,
                "damage": 6,
                "healing": 0,
                "armor": 0,
                "card_type": "spell",
                "effects": "burn_2",
            }
        }
    )


class GameConfigSchema(BaseModel):
    """Game configuration for API requests."""

    starting_hp: int = Field(default=30, description="Starting health points", ge=10, le=100)
    starting_mana: int = Field(default=1, description="Starting mana", ge=0, le=10)
    max_mana: int = Field(default=10, description="Maximum mana", ge=1, le=20)
    mana_per_turn: int = Field(default=1, description="Mana gained per turn", ge=0, le=5)

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "starting_hp": 30,
                "starting_mana": 1,
                "max_mana": 10,
                "mana_per_turn": 1,
            }
        }
    )


class BalanceGoalsSchema(BaseModel):
    """Balance goals for API requests."""

    target_winrate_min: float = Field(default=0.45, description="Minimum winrate", ge=0.0, le=1.0)
    target_winrate_max: float = Field(default=0.55, description="Maximum winrate", ge=0.0, le=1.0)
    target_turns_min: int = Field(default=8, description="Minimum game turns", ge=1, le=50)
    target_turns_max: int = Field(default=12, description="Maximum game turns", ge=1, le=50)

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "target_winrate_min": 0.45,
                "target_winrate_max": 0.55,
                "target_turns_min": 8,
                "target_turns_max": 12,
            }
        }
    )


class CreateSessionRequest(BaseModel):
    """Request to create a new balancing session."""

    cards: list[CardSchema] = Field(..., description="List of cards to balance", min_length=5)
    game_config: GameConfigSchema = Field(
        default_factory=lambda: GameConfigSchema(), description="Game configuration"
    )
    balance_goals: BalanceGoalsSchema = Field(
        default_factory=lambda: BalanceGoalsSchema(), description="Balance goals"
    )
    max_iterations: int = Field(default=20, description="Maximum iterations", ge=1, le=100)
    user_id: str | None = Field(default=None, description="Optional user ID for tracking")
    game_name: str = Field(
        default="hearthstone",
        description="Game plugin to use (default: hearthstone)",
        min_length=1,
        max_length=50,
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "cards": [
                    {
                        "name": "Fireball",
                        "cost": 4,
                        "damage": 6,
                        "healing": 0,
                        "armor": 0,
                        "card_type": "spell",
                        "effects": "burn_2",
                    }
                ],
                "max_iterations": 20,
            }
        }
    )


# ============================================================================
# Response Schemas
# ============================================================================


class SessionResponse(BaseModel):
    """Response after creating a session."""

    session_id: str = Field(..., description="Unique session identifier")
    status: str = Field(..., description="Session status (pending, running, completed, failed)")
    created_at: datetime = Field(..., description="Session creation timestamp")
    message: str = Field(..., description="Human-readable message")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "session_id": "550e8400-e29b-41d4-a716-446655440000",
                "status": "pending",
                "created_at": "2025-11-18T10:30:00Z",
                "message": "Balancing session created successfully",
            }
        }
    )


class SessionStatusResponse(BaseModel):
    """Response for session status query."""

    session_id: str = Field(..., description="Session identifier")
    status: str = Field(..., description="Session status")
    current_iteration: int = Field(..., description="Current iteration number")
    max_iterations: int = Field(..., description="Maximum iterations")
    current_fitness: float | None = Field(default=None, description="Current fitness score")
    created_at: datetime = Field(..., description="Session creation timestamp")
    updated_at: datetime = Field(..., description="Last update timestamp")
    completion_time: datetime | None = Field(default=None, description="Completion timestamp if done")
    game_name: str = Field(default="hearthstone", description="Game plugin used for this session")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "session_id": "550e8400-e29b-41d4-a716-446655440000",
                "status": "running",
                "current_iteration": 5,
                "max_iterations": 20,
                "current_fitness": 0.65,
                "created_at": "2025-11-18T10:30:00Z",
                "updated_at": "2025-11-18T10:31:30Z",
                "completion_time": None,
            }
        }
    )


class BalanceResultResponse(BaseModel):
    """Response for completed balancing results."""

    session_id: str = Field(..., description="Session identifier")
    status: str = Field(..., description="Session status (should be 'completed')")
    balanced_cards: list[CardSchema] = Field(..., description="Balanced cards")
    initial_fitness: float = Field(..., description="Initial fitness score")
    final_fitness: float = Field(..., description="Final fitness score")
    total_iterations: int = Field(..., description="Total iterations performed")
    improvement: float = Field(..., description="Fitness improvement percentage")
    reasoning_summary: str = Field(..., description="Summary of balancing reasoning")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "session_id": "550e8400-e29b-41d4-a716-446655440000",
                "status": "completed",
                "balanced_cards": [],
                "initial_fitness": 0.45,
                "final_fitness": 0.78,
                "total_iterations": 15,
                "improvement": 73.3,
                "reasoning_summary": "Improved cost efficiency and archetype balance",
            }
        }
    )


class ErrorResponse(BaseModel):
    """Error response schema."""

    error: str = Field(..., description="Error type")
    detail: str = Field(..., description="Error details")
    timestamp: datetime = Field(default_factory=datetime.now, description="Error timestamp")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "error": "Session not found",
                "detail": "Session ID '123' does not exist",
                "timestamp": "2025-11-18T10:30:00Z",
            }
        }
    )


class HealthCheckResponse(BaseModel):
    """Health check response."""

    status: str = Field(default="healthy", description="Service health status")
    timestamp: datetime = Field(default_factory=datetime.now, description="Check timestamp")
    active_sessions: int = Field(default=0, description="Number of active sessions")
    version: str = Field(default="1.0.0", description="API version")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "status": "healthy",
                "timestamp": "2025-11-18T10:30:00Z",
                "active_sessions": 3,
                "version": "1.0.0",
            }
        }
    )


class PauseSessionResponse(BaseModel):
    """Response after pausing a session (Day 41)."""

    session_id: str = Field(..., description="Session identifier that was paused")
    status: str = Field(..., description="New session status (should be 'paused')")
    iteration: int = Field(..., description="Iteration number where session was paused")
    message: str = Field(..., description="Human-readable message")
    timestamp: datetime = Field(default_factory=datetime.now, description="Pause timestamp")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "session_id": "550e8400-e29b-41d4-a716-446655440000",
                "status": "paused",
                "iteration": 5,
                "message": "Session paused successfully at iteration 5",
                "timestamp": "2025-11-22T10:30:00Z",
            }
        }
    )


class ResumeSessionResponse(BaseModel):
    """Response after resuming a session (Day 41)."""

    session_id: str = Field(..., description="Session identifier that was resumed")
    status: str = Field(..., description="New session status (should be 'running')")
    resume_from_iteration: int = Field(..., description="Iteration number session will resume from")
    message: str = Field(..., description="Human-readable message")
    timestamp: datetime = Field(default_factory=datetime.now, description="Resume timestamp")

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "session_id": "550e8400-e29b-41d4-a716-446655440000",
                "status": "running",
                "resume_from_iteration": 6,
                "message": "Session resumed successfully, continuing from iteration 6",
                "timestamp": "2025-11-22T10:35:00Z",
            }
        }
    )
