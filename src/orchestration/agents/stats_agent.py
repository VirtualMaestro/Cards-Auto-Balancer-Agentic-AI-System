"""Stats Balancing Agent - Specializes in damage/healing/armor optimization.

This agent focuses on balancing raw stat values to ensure fair power levels
across cards while maintaining role diversity.
"""

import logging
from typing import SupportsFloat, cast

from src import config
from src.orchestration.agents.base_agent import StrategyAgent
from src.orchestration.errors import ProposalError
from src.orchestration.registry import AgentRegistry
from src.orchestration.types import AgentProposal, AgentType, CardModification
from src.orchestration.state import BalanceState
from src.models.card import CardParameter

logger = logging.getLogger(__name__)


@AgentRegistry.register
class StatsBalancingAgent(StrategyAgent):
    """Agent specializing in raw stat optimization.

    This agent analyzes:
    - Damage output balance across cards
    - Healing efficiency and sustainability
    - Armor values and defensive capabilities
    - Power level distribution by card type

    Strategy:
    - Identify cards with extreme stat values
    - Balance offensive vs defensive capabilities
    - Ensure stat progression matches card costs
    - Maintain distinct card roles (damage dealer, healer, tank)
    """

    agent_id = AgentType.STATS_BALANCING
    agent_name = "Stats Balancing Specialist"
    specialization = "Damage, healing, and armor stat optimization"

    async def propose_changes(self, state: BalanceState) -> AgentProposal:
        """Propose stat adjustments to balance power levels.

        Analyzes current cards and metrics to identify stat imbalances,
        then proposes damage/healing/armor adjustments.

        Args:
            state: Current balancing state

        Returns:
            AgentProposal with stat adjustments

        Raises:
            ProposalError: If proposal generation fails
        """
        try:
            # Build specialized prompt
            prompt = self._build_prompt(state)

            # Invoke LLM
            logger.debug(f"{self.agent_name}: Invoking LLM for stats analysis")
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
        """Build specialized prompt for stats analysis.

        Args:
            state: Current balancing state

        Returns:
            Formatted prompt for LLM
        """
        # Analyze stat distribution (pass full state for original_cards access)
        stats_analysis = self._analyze_stat_distribution(state)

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

        prompt = f"""You are a **Stats Balancing Specialist** for card game balancing.

Your expertise: Analyzing and optimizing damage, healing, and armor statistics.

## MULTI-AGENT CONTEXT

**Important:** You are competing with 4 other specialized agents:
- **Archetype Specialist** (handles aggro/control/midrange balance)
- **Global Scaling Specialist** (handles game pace and global power level)
- **Cost Adjustment Specialist** (handles mana cost optimization)
- **Effects Specialist** (handles card effects like taunt, burn)

Only ONE agent's proposal will be selected per iteration based on fitness improvement.
**Focus on your specialty:** Raw stat balance (damage/healing/armor optimization).
**Avoid recently modified cards** to prevent oscillation.

## CURRENT STATE

**Iteration:** {state.iteration}/{state.max_iterations}

**Current Metrics:**
{metrics_str}

**Balance Goals:**
{goals_str}

**Stat Distribution Analysis:**
{stats_analysis}

## YOUR TASK

Analyze card statistics and propose damage/healing/armor adjustments to improve balance.

**Focus Areas:**
1. Identify cards with extreme or outlier stat values
2. Balance offensive (damage) vs defensive (healing/armor) capabilities
3. Ensure power levels scale appropriately with card costs
4. Maintain role diversity (damage dealers, healers, tanks)
5. Address archetype imbalances (e.g., aggro cards too weak, control cards too strong)

**Important Constraints:**
- You can modify 'damage', 'healing', and 'armor' parameters (NOT cost)
- Minimum value for any stat is 0
- Maximum recommended values: damage={config.STAT_MAX_DAMAGE}, healing={config.STAT_MAX_HEALING}, armor={config.STAT_MAX_ARMOR}
- Propose 1-5 changes per iteration (prioritize high-impact changes)
- Changes should improve fitness score

## OUTPUT FORMAT

Respond with a JSON object containing:

{{
  "proposed_changes": [
    {{
      "card_name": "CardName",
      "parameter": "damage",
      "old_value": 8,
      "new_value": 6,
      "reasoning": "Explain why this specific change improves balance"
    }}
  ],
  "predicted_fitness": 0.78,
  "reasoning": "Overall strategy: why these stat changes will improve balance",
  "confidence": 0.75,
  "alternative_approaches": [
    "Other strategies you considered but didn't choose"
  ]
}}

**Required:**
- `proposed_changes`: List of 1-5 specific stat modifications
- `predicted_fitness`: Your prediction of fitness score after these changes (0.0-1.0)
- `reasoning`: Explain your overall stat balancing strategy
- `confidence`: Your confidence in this proposal (0.0-1.0)
- `alternative_approaches`: Other stat strategies you considered

Provide your response as valid JSON."""

        return prompt

    def _analyze_stat_distribution(self, state: BalanceState) -> str:
        """Analyze stat distribution across cards.

        Args:
            state: Current balancing state (provides current_cards and original_cards)

        Returns:
            Formatted string with stat analysis
        """
        cards = state.current_cards
        # Build mapping of original costs for archetype classification
        # This prevents cards from "flipping archetypes" when cost is modified
        original_costs = {card.name: card.cost for card in state.original_cards}

        lines = []

        # Header
        lines.append("Card | Cost | Damage | Healing | Armor | Total Power | Type | Archetype")
        lines.append("-" * 90)

        # Card details
        for card in cards:
            total_power = card.damage + card.healing + card.armor

            # Infer archetype from ORIGINAL cost using config thresholds
            original_cost = original_costs.get(card.name, card.cost)
            if original_cost <= config.AGGRO_MAX_COST:
                archetype = "Aggro"
            elif original_cost >= config.CONTROL_MIN_COST:
                archetype = "Control"
            else:
                archetype = "Midrange"

            lines.append(
                f"{card.name:15s} | {card.cost:4d} | {card.damage:6d} | "
                f"{card.healing:7d} | {card.armor:5d} | {total_power:11d} | "
                f"{card.card_type:7s} | {archetype}"
            )

        # Summary statistics
        lines.append("")
        lines.append("Summary Statistics:")
        avg_damage = sum(c.damage for c in cards) / len(cards) if cards else 0
        avg_healing = sum(c.healing for c in cards) / len(cards) if cards else 0
        avg_armor = sum(c.armor for c in cards) / len(cards) if cards else 0

        lines.append(f"- Average Damage: {avg_damage:.1f}")
        lines.append(f"- Average Healing: {avg_healing:.1f}")
        lines.append(f"- Average Armor: {avg_armor:.1f}")

        # Identify outliers
        lines.append("")
        lines.append("Potential Outliers:")
        max_damage_card = max(cards, key=lambda c: c.damage) if cards else None
        min_damage_card = min(cards, key=lambda c: c.damage) if cards else None

        if max_damage_card:
            lines.append(f"- Highest Damage: {max_damage_card.name} ({max_damage_card.damage})")
        if min_damage_card:
            lines.append(f"- Lowest Damage: {min_damage_card.name} ({min_damage_card.damage})")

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

            # Validate all changes are for stat parameters (not cost)
            valid_params = {CardParameter.DAMAGE, CardParameter.HEALING, CardParameter.ARMOR}
            for change in changes:
                if change.parameter not in valid_params:
                    raise ValueError(
                        f"StatsBalancingAgent can only modify {[p.value for p in valid_params]}, "
                        f"got '{change.parameter.value}' for {change.card_name}"
                    )

            # Extract other fields with proper type handling
            predicted_fitness_raw = response.get("predicted_fitness", 0.5)
            predicted_fitness = float(cast(SupportsFloat, predicted_fitness_raw)) if predicted_fitness_raw is not None else 0.5

            reasoning_raw = response.get("reasoning", "Stats balancing strategy")
            reasoning = str(reasoning_raw) if reasoning_raw is not None else "Stats balancing strategy"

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
