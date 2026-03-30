"""Agent registry for automatic discovery and instantiation.

This module provides a decorator-based registry pattern that allows
agents to self-register, making it easy to add new agents without
modifying orchestrator code.
"""

import logging

from src.orchestration.llm_client import AsyncLLMClient
from src.orchestration.agents.base_agent import StrategyAgent
from src.orchestration.types import AgentType

logger = logging.getLogger(__name__)


class AgentRegistry:
    """Registry for strategy agents using decorator pattern.

    Agents register themselves using the @AgentRegistry.register decorator.
    The orchestrator can then discover and instantiate all registered agents
    automatically.

    Usage:
        @AgentRegistry.register
        class MyAgent(StrategyAgent):
            agent_id = "my_agent"
            # ... implementation
    """

    _agents: dict[str, type[StrategyAgent]] = {}

    @classmethod
    def register(cls, agent_class: type[StrategyAgent]) -> type[StrategyAgent]:
        """Decorator to register an agent class.

        Args:
            agent_class: The StrategyAgent subclass to register

        Returns:
            The same agent class (allows decorator usage)

        Raises:
            ValueError: If agent_id is already registered
        """
        agent_id = agent_class.agent_id

        if agent_id in cls._agents:
            existing = cls._agents[agent_id]
            raise ValueError(
                f"Agent ID '{agent_id}' already registered by {existing.__name__}"
            )

        cls._agents[agent_id] = agent_class
        logger.info(f"Registered agent: {agent_class.agent_name} ({agent_id})")

        return agent_class

    @classmethod
    def get_agent_class(cls, agent_id: AgentType | str) -> type[StrategyAgent]:
        """Get agent class by ID.

        Args:
            agent_id: Unique agent identifier (AgentType enum or string)

        Returns:
            Agent class

        Raises:
            KeyError: If agent_id not found
        """
        # Convert AgentType enum to string for dictionary lookup
        id_str = agent_id.value if isinstance(agent_id, AgentType) else agent_id

        if id_str not in cls._agents:
            raise KeyError(f"No agent registered with ID '{id_str}'")

        return cls._agents[id_str]

    @classmethod
    def get_all_agent_classes(cls) -> dict[str, type[StrategyAgent]]:
        """Get all registered agent classes.

        Returns:
            Dictionary mapping agent_id -> agent_class
        """
        return cls._agents.copy()

    @classmethod
    def create_agent(cls, agent_id: AgentType | str, llm_client: AsyncLLMClient) -> StrategyAgent:
        """Instantiate a registered agent.

        Args:
            agent_id: Unique agent identifier (AgentType enum or string)
            llm_client: Async LLM client for the agent

        Returns:
            Instantiated agent

        Raises:
            KeyError: If agent_id not found
        """
        agent_class = cls.get_agent_class(agent_id)
        return agent_class(llm_client)

    @classmethod
    def create_all_agents(cls, llm_client: AsyncLLMClient) -> list[StrategyAgent]:
        """Create instances of all registered agents.

        Args:
            llm_client: Async LLM client to share across agents

        Returns:
            List of instantiated agents
        """
        agents = []
        for agent_id, agent_class in sorted(cls._agents.items()):
            agent = agent_class(llm_client)
            agents.append(agent)
            logger.debug(f"Created agent: {agent.agent_name}")

        logger.info(f"Created {len(agents)} agents")
        return agents

    @classmethod
    def clear_registry(cls) -> None:
        """Clear all registered agents.

        Useful for testing. Not recommended for production use.
        """
        cls._agents.clear()
        logger.warning("Agent registry cleared")

    @classmethod
    def list_registered_agents(cls) -> list[str]:
        """List IDs of all registered agents.

        Returns:
            List of agent IDs
        """
        return sorted(cls._agents.keys())
