"""Custom exceptions for multi-agent orchestration.

This module defines specialized exceptions for agent-related errors.
"""

from src.orchestration.types import AgentType


class AgentError(Exception):
    """Base exception for agent-related errors.

    Attributes:
        agent_id: ID of the agent that encountered the error (AgentType enum or string)
        message: Error message
    """

    def __init__(self, agent_id: AgentType | str, message: str):
        """Initialize agent error.

        Args:
            agent_id: ID of the failing agent (AgentType enum or string)
            message: Error description
        """
        # Convert AgentType enum to string for storage and display
        self.agent_id = agent_id.value if isinstance(agent_id, AgentType) else agent_id
        self.message = message
        super().__init__(f"Agent '{self.agent_id}': {message}")


class ProposalError(AgentError):
    """Exception raised when proposal generation fails."""
    pass


class OrchestratorError(Exception):
    """Exception raised by orchestrator during coordination."""
    pass
