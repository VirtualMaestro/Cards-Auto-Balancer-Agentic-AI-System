"""LLM client package.

This package contains the async LLM client used by the multi-agent orchestrator:
- AsyncLLMClient for parallel LLM calls
- Retry logic with exponential backoff
- Error handling for API failures

Used by all agents in the multi-agent orchestrator system.
"""

from src.orchestration.llm_client import (
    AsyncLLMClient,
    get_global_async_client,
    invoke_llm_async,
    LLMError,
)

from src.orchestration.state import (
    BalanceState,
    BalanceStateDict,
    IterationLog,
    Metrics,
)

from src.orchestration.agents.base_agent import StrategyAgent
from src.orchestration.registry import AgentRegistry
from src.orchestration.types import AgentProposal, CardModification
from src.orchestration.errors import AgentError, ProposalError, OrchestratorError
from src.orchestration.orchestrator import BalancingOrchestrator
from src.orchestration.graph import (
    create_multiagent_orchestrator,
    run_multiagent_orchestrator,
    run_multiagent_orchestrator_streaming,
)

# Import agents to trigger registration
from src.orchestration.agents.cost_agent import CostAdjustmentAgent
from src.orchestration.agents.stats_agent import StatsBalancingAgent
from src.orchestration.agents.archetype_agent import ArchetypeSpecificAgent
from src.orchestration.agents.global_agent import GlobalScalingAgent
from src.orchestration.agents.effects_agent import EffectsSpecialistAgent

__all__ = [
    "AsyncLLMClient",
    "get_global_async_client",
    "invoke_llm_async",
    "LLMError",
    # State models
    "BalanceState",
    "BalanceStateDict",
    "IterationLog",
    "Metrics",
    "StrategyAgent",
    "AgentRegistry",
    "AgentProposal",
    "CardModification",
    "AgentError",
    "ProposalError",
    "OrchestratorError",
    "BalancingOrchestrator",
    "create_multiagent_orchestrator",
    "run_multiagent_orchestrator",
    "run_multiagent_orchestrator_streaming",
    "CostAdjustmentAgent",
    "StatsBalancingAgent",
    "ArchetypeSpecificAgent",
    "GlobalScalingAgent",
    "EffectsSpecialistAgent",
]
