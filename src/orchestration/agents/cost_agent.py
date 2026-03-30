"""Cost Adjustment Agent - Specializes in mana cost optimization.

This agent focuses on balancing mana costs to ensure fair cost-to-power ratios
and proper mana curve distribution across archetypes.
"""

import logging
from typing import SupportsFloat, cast

from src import config
from src.orchestration.agents.base_agent import StrategyAgent
from src.orchestration.errors import ProposalError
from src.orchestration.registry import AgentRegistry
from src.orchestration.types import AgentProposal, AgentType, CardModification
from src.orchestration.state import BalanceState
from src.models.card import Card, CardParameter

logger = logging.getLogger(__name__)


@AgentRegistry.register
class CostAdjustmentAgent(StrategyAgent):
    """Agent specializing in mana cost optimization.

    This agent analyzes:
    - Damage-per-mana and healing-per-mana ratios
    - Mana curve distribution across archetypes
    - Cost efficiency imbalances between card types
    - Overcosted and undercosted cards

    Strategy:
    - Identify cards with poor cost-to-power ratios
    - Adjust costs to match power level
    - Ensure reasonable mana curves for each archetype
    """

    agent_id = AgentType.COST_ADJUSTMENT
    agent_name = "Cost Adjustment Specialist"
    specialization = "Mana cost optimization and cost-to-power ratio balancing"

    async def propose_changes(self, state: BalanceState) -> AgentProposal:
        """Propose cost adjustments to balance power levels.

        Analyzes current cards and metrics to identify cost imbalances,
        then proposes mana cost adjustments.

        Args:
            state: Current balancing state

        Returns:
            AgentProposal with cost adjustments

        Raises:
            ProposalError: If proposal generation fails
        """
        try:
            # Build specialized prompt
            prompt = self._build_prompt(state)

            # Invoke LLM
            logger.debug(f"{self.agent_name}: Invoking LLM for cost analysis")
            response = await self._invoke_llm(prompt)

            # Parse response into proposal
            proposal = self._parse_response(response)

            logger.info(
                f"{self.agent_name}: Proposed {len(proposal.proposed_changes)} changes, "
                f"predicted fitness={proposal.predicted_fitness:.3f}"
            )

            return proposal

        except Exception as e:
            logger.error(f"{self.agent_name}: Failed to generate proposal: {e}")
            raise ProposalError(self.agent_id, str(e)) from e

    def _build_prompt(self, state: BalanceState) -> str:
        """Build specialized prompt for cost analysis.

        Args:
            state: Current balancing state

        Returns:
            Formatted prompt for LLM
        """
        # Calculate cost efficiency metrics
        cards_data = self._analyze_cost_efficiency(state.current_cards)

        # Format current metrics
        if state.current_metrics is not None:
            metrics_str = f"""
            - Aggro Win Rate: {state.current_metrics['aggro_wr']:.2%}
            - Control Win Rate: {state.current_metrics['control_wr']:.2%}
            - Midrange Win Rate: {state.current_metrics['midrange_wr']:.2%}
            - Average Game Duration: {state.current_metrics['avg_turns']:.1f} turns
            - Current Fitness: {state.fitness_score:.3f}
            """.strip()
        else:
            metrics_str = "No metrics available yet (initial iteration)"

        # Format balance goals
        goals_str = f"""
            - Target Win Rate Range: {state.balance_goals.target_winrate_min:.0%} - {state.balance_goals.target_winrate_max:.0%}
            - Target Game Duration: {state.balance_goals.target_turns_min}-{state.balance_goals.target_turns_max} turns
            """.strip()

        prompt = f"""You are a **Cost Adjustment Specialist** for card game balancing.

            Your expertise: Analyzing mana cost efficiency and optimizing cost-to-power ratios.

            ## MULTI-AGENT CONTEXT

            **Important:** You are competing with 4 other specialized agents:
            - **Archetype Specialist** (handles aggro/control/midrange balance)
            - **Global Scaling Specialist** (handles game pace and global power level)
            - **Stats Balancing Specialist** (handles damage/healing/armor)
            - **Effects Specialist** (handles card effects like taunt, burn)

            Only ONE agent's proposal will be selected per iteration based on fitness improvement.
            **Focus on your specialty:** Mana cost efficiency and cost-to-power ratios.
            **Avoid recently modified cards** to prevent oscillation.

            ## CURRENT STATE

            **Iteration:** {state.iteration}/{state.max_iterations}

            **Current Metrics:**
            {metrics_str}

            **Balance Goals:**
            {goals_str}

            **Cost Efficiency Analysis:**
            {cards_data}

            ## YOUR TASK

            Analyze the cost efficiency of cards and propose mana cost adjustments to improve balance.

            **Focus Areas:**
            1. Identify cards with poor damage-per-mana or healing-per-mana ratios
            2. Find cards that are significantly over-costed or under-costed
            3. Consider mana curve distribution across archetypes
            4. Ensure aggro cards are affordable (low cost), control cards are expensive (high cost)

            **Important Constraints:**
            - You can ONLY modify the 'cost' parameter (not damage, healing, or armor)
            - Minimum cost is 0, maximum cost is {config.STAT_MAX_COST}
            - Propose 1-5 changes per iteration (prioritize high-impact changes)
            - Changes should improve fitness score

            ## OUTPUT FORMAT

            Respond with a JSON object containing:

            {{
            "proposed_changes": [
                {{
                "card_name": "CardName",
                "parameter": "cost",
                "old_value": 5,
                "new_value": 4,
                "reasoning": "Explain why this specific change improves balance"
                }}
            ],
            "predicted_fitness": 0.75,
            "reasoning": "Overall strategy: why these cost changes will improve balance",
            "confidence": 0.8,
            "alternative_approaches": [
                "Other strategies you considered but didn't choose"
            ]
            }}

            **Required:**
            - `proposed_changes`: List of 1-5 specific cost modifications
            - `predicted_fitness`: Your prediction of fitness score after these changes (0.0-1.0)
            - `reasoning`: Explain your overall cost adjustment strategy
            - `confidence`: Your confidence in this proposal (0.0-1.0)
            - `alternative_approaches`: Other cost strategies you considered

            Provide your response as valid JSON."""

        return prompt

    def _analyze_cost_efficiency(self, cards: list[Card]) -> str:
        """Analyze cost efficiency for all cards.

        Args:
            cards: Current cards

        Returns:
            Formatted string with cost efficiency analysis
        """
        lines = []
        lines.append("Card | Cost | Damage | Healing | Armor | Dmg/Cost | Heal/Cost | Type")
        lines.append("-" * 80)

        for card in cards:
            # Zero-cost cards have undefined efficiency - show "N/A"
            if card.cost > 0:
                dmg_per_cost_str = f"{card.damage / card.cost:8.2f}"
                heal_per_cost_str = f"{card.healing / card.cost:9.2f}"
            else:
                dmg_per_cost_str = "     N/A"
                heal_per_cost_str = "      N/A"

            lines.append(
                f"{card.name:15s} | {card.cost:4d} | {card.damage:6d} | "
                f"{card.healing:7d} | {card.armor:5d} | {dmg_per_cost_str} | "
                f"{heal_per_cost_str} | {card.card_type}"
            )

        return "\n".join(lines)

    def _parse_response(self, response: dict[str, object]) -> AgentProposal:
        """Parse LLM response into AgentProposal.

        Args:
            response: Parsed JSON from LLM

        Returns:
            Structured AgentProposal

        Raises:
            ProposalError: If response is invalid
        """
        try:
            # Parse proposed changes
            changes_data = response.get("proposed_changes", [])
            if not isinstance(changes_data, list):
                raise ValueError("proposed_changes must be a list")

            changes = [
                CardModification(**change)  # type: ignore[arg-type]
                for change in changes_data
            ]

            # Validate all changes are for 'cost' parameter
            for change in changes:
                if change.parameter != CardParameter.COST:
                    raise ValueError(
                        f"CostAdjustmentAgent can only modify 'cost', "
                        f"got '{change.parameter.value}' for {change.card_name}"
                    )

            # Extract other fields with proper type handling
            predicted_fitness_raw = response.get("predicted_fitness", 0.5)
            predicted_fitness = float(cast(SupportsFloat, predicted_fitness_raw)) if predicted_fitness_raw is not None else 0.5

            reasoning_raw = response.get("reasoning", "Cost adjustment strategy")
            reasoning = str(reasoning_raw) if reasoning_raw is not None else "Cost adjustment strategy"

            confidence_raw = response.get("confidence", 0.5)
            confidence = float(cast(SupportsFloat, confidence_raw)) if confidence_raw is not None else 0.5

            alternatives = response.get("alternative_approaches", [])

            if not isinstance(alternatives, list):
                alternatives = []

            return AgentProposal(
                agent_id=self.agent_id,
                agent_name=self.agent_name,
                proposed_changes=changes,
                predicted_fitness=predicted_fitness,
                reasoning=reasoning,
                confidence=confidence,
                alternative_approaches=alternatives,
            )

        except Exception as e:
            logger.error(f"Failed to parse LLM response: {e}")
            raise ProposalError(self.agent_id, f"Invalid response format: {e}") from e
