"""Data models for multi-agent proposals and modifications.

This module defines the structured data models used by agents to propose
card modifications and communicate with the orchestrator.
"""

from enum import StrEnum

from pydantic import BaseModel, Field, field_validator

from src.models.card import CardParameter


class AgentType(StrEnum):
    """Agent types in the multi-agent balancing system.

    This enum provides type safety for agent identifiers throughout the system.
    Values are lowercase strings matching the agent_id attributes in agent classes.

    Usage:
        >>> AgentType.COST_ADJUSTMENT
        'cost_adjustment'
        >>> AgentType("stats_balancing")
        <AgentType.STATS_BALANCING: 'stats_balancing'>
    """
    COST_ADJUSTMENT = "cost_adjustment"
    STATS_BALANCING = "stats_balancing"
    ARCHETYPE_SPECIFIC = "archetype_specific"
    GLOBAL_SCALING = "global_scaling"
    EFFECTS_SPECIALIST = "effects_specialist"


class GamePaceDirective(StrEnum):
    """Game pace directives for global scaling adjustments.

    This enum provides type safety for game pace directives used by the
    GlobalScalingAgent to indicate the intended direction of pace changes.

    Values:
        SLOW_DOWN: Games are ending too fast, need to increase survivability
                   (increase healing/armor OR decrease damage)
        SPEED_UP: Games are dragging on too long, need to increase lethality
                  (increase damage OR decrease healing/armor)
        BALANCED: Game pace is within target range, no pace adjustment needed

    Usage:
        >>> GamePaceDirective.SLOW_DOWN
        'slow_down'
        >>> GamePaceDirective("speed_up")
        <GamePaceDirective.SPEED_UP: 'speed_up'>
    """
    SLOW_DOWN = "slow_down"
    SPEED_UP = "speed_up"
    BALANCED = "balanced"


class CardModification(BaseModel):
    """Represents a single proposed modification to a card.

    Attributes:
        card_name: Name of the card to modify
        parameter: Which parameter to change (CardParameter enum)
        old_value: Current value of the parameter
        new_value: Proposed new value
        reasoning: Explanation for this specific change

    Note:
        The parameter field accepts both CardParameter enums and strings
        (for backward compatibility with LLM responses). Strings are
        automatically converted to enums via the validator.
    """
    card_name: str = Field(..., description="Name of card to modify")
    parameter: CardParameter = Field(..., description="Parameter to change (cost, damage, healing, armor)")
    old_value: int = Field(..., description="Current value")
    new_value: int = Field(..., description="Proposed new value")
    reasoning: str = Field(..., description="Explanation for this change")

    @field_validator("parameter", mode="before")
    @classmethod
    def convert_string_to_enum(cls, v: str | CardParameter) -> CardParameter:
        """Convert string parameter names to CardParameter enum.

        This validator allows LLM responses (which return strings like "damage")
        to be automatically converted to the appropriate enum value.

        Args:
            v: Either a CardParameter enum or a string parameter name

        Returns:
            CardParameter enum value

        Raises:
            ValueError: If string is not a valid parameter name

        Example:
            >>> CardModification(card_name="Fireball", parameter="damage", ...)
            # Automatically converts "damage" to CardParameter.DAMAGE
        """
        if isinstance(v, str):
            return CardParameter(v.lower())
        return v

    def to_dict(self) -> dict[str, object]:
        """Convert to dictionary for database storage.

        Returns:
            Dictionary representation with parameter as string value
        """
        return {
            "card_name": self.card_name,
            "parameter": self.parameter.value,  # Store as string in database
            "old_value": self.old_value,
            "new_value": self.new_value,
            "reasoning": self.reasoning,
        }


class AgentProposal(BaseModel):
    """Represents an agent's complete proposal for balancing changes.

    Attributes:
        agent_id: Unique identifier for the agent (AgentType enum)
        agent_name: Human-readable agent name
        proposed_changes: List of specific card modifications
        predicted_fitness: Agent's prediction of fitness after changes (0.0-1.0)
        reasoning: Overall reasoning for the proposal strategy
        confidence: Agent's confidence in this proposal (0.0-1.0)
        alternative_approaches: Other strategies considered but not chosen

    Note:
        The agent_id field accepts both AgentType enums and strings
        (for backward compatibility with database/LLM responses). Strings are
        automatically converted to enums via the validator.
    """
    agent_id: AgentType = Field(..., description="Unique agent identifier")
    agent_name: str = Field(..., description="Human-readable agent name")
    proposed_changes: list[CardModification] = Field(
        default_factory=list,
        description="List of specific card modifications"
    )
    predicted_fitness: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Predicted fitness score after changes"
    )
    reasoning: str = Field(..., description="Overall strategy reasoning")
    confidence: float = Field(
        default=0.5,
        ge=0.0,
        le=1.0,
        description="Confidence in this proposal"
    )
    alternative_approaches: list[str] = Field(
        default_factory=list,
        description="Other strategies considered"
    )

    @field_validator("agent_id", mode="before")
    @classmethod
    def convert_agent_id_to_enum(cls, v: str | AgentType) -> AgentType:
        """Convert string agent IDs to AgentType enum.

        This validator allows database/LLM responses (which return strings)
        to be automatically converted to the appropriate enum value.

        Args:
            v: Either an AgentType enum or a string agent ID

        Returns:
            AgentType enum value

        Raises:
            ValueError: If string is not a valid agent ID

        Example:
            >>> AgentProposal(agent_id="cost_adjustment", ...)
            # Automatically converts "cost_adjustment" to AgentType.COST_ADJUSTMENT
        """
        if isinstance(v, str):
            return AgentType(v.lower())
        return v

    def to_dict(self) -> dict[str, object]:
        """Convert to dictionary for database storage.

        Returns:
            Dictionary representation with agent_id as string value
        """
        return {
            "agent_id": self.agent_id.value,  # Store as string in database
            "agent_name": self.agent_name,
            "proposed_changes": [change.to_dict() for change in self.proposed_changes],
            "predicted_fitness": self.predicted_fitness,
            "reasoning": self.reasoning,
            "confidence": self.confidence,
            "alternative_approaches": self.alternative_approaches,
        }
