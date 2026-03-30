"""Abstract base class for specialized strategy agents.

This module defines the StrategyAgent interface that all specialized
agents must implement for multi-agent coordination.
"""

import logging
from abc import ABC, abstractmethod
from typing import ClassVar

from src.orchestration.llm_client import AsyncLLMClient
from src.orchestration.types import AgentProposal, AgentType
from src.orchestration.state import BalanceState

logger = logging.getLogger(__name__)


class StrategyAgent(ABC):
    """Abstract base class for specialized card balancing agents.

    Each agent specializes in one balancing strategy (cost, stats, archetype, etc.)
    and proposes modifications based on its expertise.

    Subclasses must implement:
    - propose_changes(): Generate proposals based on current state
    - Provide agent_id, agent_name, and specialization as class attributes

    Attributes:
        agent_id: Unique identifier for this agent type (AgentType enum)
        agent_name: Human-readable name
        specialization: Description of agent's focus area
        llm_client: Async LLM client for AI-powered reasoning
    """

    # Class attributes to be overridden by subclasses
    agent_id: ClassVar[AgentType]  # Must be set by subclasses
    agent_name: str = "Base Agent"
    specialization: str = "Generic balancing"

    def __init__(self, llm_client: AsyncLLMClient):
        """Initialize strategy agent.

        Args:
            llm_client: Async LLM client for AI reasoning
        """
        self.llm_client = llm_client
        logger.debug(f"Initialized {self.agent_name} ({self.agent_id})")

    @abstractmethod
    async def propose_changes(self, state: BalanceState) -> AgentProposal:
        """Propose card modifications based on current state.

        This method must be implemented by each specialized agent to provide
        its unique balancing strategy.

        Args:
            state: Current balancing state with cards, metrics, and history

        Returns:
            AgentProposal with proposed changes and predicted fitness

        Raises:
            AgentError: If proposal generation fails
        """
        pass

    def _build_prompt(self, state: BalanceState) -> str:
        """Build LLM prompt for this agent's specialization.

        Subclasses should override this to create specialized prompts.

        Args:
            state: Current balancing state

        Returns:
            Formatted prompt string for LLM
        """
        # Default implementation - subclasses should override
        return f"""
            You are a card balancing specialist focusing on: {self.specialization}

            Current State:
            - Fitness: {state.fitness_score:.3f}
            - Iteration: {state.iteration}/{state.max_iterations}

            Analyze the current cards and propose balancing changes.
            """

    async def _invoke_llm(self, prompt: str) -> dict[str, object]:
        """Invoke LLM with error handling.

        Args:
            prompt: Prompt to send to LLM

        Returns:
            Parsed JSON response from LLM

        Raises:
            AgentError: If LLM invocation fails
        """
        try:
            response = await self.llm_client.invoke(prompt)
            return response
        except Exception as e:
            from src.orchestration.errors import AgentError
            raise AgentError(self.agent_id, f"LLM invocation failed: {e}") from e

    def __repr__(self) -> str:
        """String representation of agent.

        Returns:
            Agent identification string
        """
        return f"<{self.__class__.__name__}(id={self.agent_id})>"
