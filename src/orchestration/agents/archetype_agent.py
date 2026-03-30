"""Archetype Specialist Agent - Specializes in deck archetype balance.

This agent focuses on balancing win rates across aggro, control, and midrange
archetypes to ensure diverse viable strategies.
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
class ArchetypeSpecificAgent(StrategyAgent):
    """Agent specializing in deck archetype balance.

    This agent analyzes:
    - Win rate disparities between aggro, control, and midrange
    - Archetype-specific card power levels
    - Mana curve appropriateness for each archetype
    - Role fulfillment (fast aggro, late-game control, versatile midrange)

    Strategy:
    - Identify which archetypes are over/underperforming
    - Target cards that define archetype identity
    - Adjust parameters to strengthen weak archetypes
    - Ensure each archetype has viable win conditions
    """

    agent_id = AgentType.ARCHETYPE_SPECIFIC
    agent_name = "Archetype Balance Specialist"
    specialization = "Aggro/Control/Midrange archetype win rate balancing"

    async def propose_changes(self, state: BalanceState) -> AgentProposal:
        """Propose archetype-specific adjustments to balance win rates.

        Analyzes archetype performance and proposes targeted changes to
        cards that define each archetype's strategy.

        Args:
            state: Current balancing state

        Returns:
            AgentProposal with archetype-targeted adjustments

        Raises:
            ProposalError: If proposal generation fails
        """
        try:
            # Build specialized prompt
            prompt = self._build_prompt(state)

            # Invoke LLM
            logger.debug(f"{self.agent_name}: Invoking LLM for archetype analysis")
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
        """Build specialized prompt for archetype analysis.

        Args:
            state: Current balancing state

        Returns:
            Formatted prompt for LLM
        """
        # Analyze archetype-specific performance
        archetype_analysis = self._analyze_archetype_performance(state)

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

        prompt = f"""You are an **Archetype Balance Specialist** for card game balancing.
            Your expertise: Analyzing and optimizing win rates across deck archetypes (aggro, control, midrange).

            ## MULTI-AGENT CONTEXT

            **Important:** You are competing with 4 other specialized agents:
            - **Global Scaling Specialist** (handles game pace and global power level)
            - **Cost Adjustment Specialist** (handles mana cost optimization)
            - **Stats Balancing Specialist** (handles damage/healing/armor)
            - **Effects Specialist** (handles card effects like taunt, burn)

            Only ONE agent's proposal will be selected per iteration based on fitness improvement.
            **Focus on your specialty:** Archetype win rate balance (aggro/control/midrange).
            **Avoid recently modified cards** to prevent oscillation.
            **Priority:** When archetype imbalance is severe (>{config.GLOBAL_AGENT_ARCHETYPE_DEVIATION_THRESHOLD:.0%}), your proposals get 3x priority weight.

            ## CURRENT STATE

            **Iteration:** {state.iteration}/{state.max_iterations}

            **Current Metrics:**
            {metrics_str}

            **Balance Goals:**
            {goals_str}

            **Archetype Performance Analysis:**
            {archetype_analysis}

            ## YOUR TASK

            Analyze archetype performance and propose card adjustments to balance win rates across aggro, control, and midrange.

            **Focus Areas:**
            1. Identify which archetypes are over/underperforming (outside target range)
            2. Find cards that are critical to each archetype's strategy
            3. Propose targeted adjustments to strengthen weak archetypes or weaken strong ones
            4. Consider archetype identity (aggro = fast/cheap, control = expensive/powerful, midrange = versatile)
            5. Ensure each archetype has viable win conditions

            **Archetype Characteristics:**
            - **Aggro:** Low-cost cards (0-{config.AGGRO_MAX_COST} mana), high early damage, fast wins
            - **Control:** High-cost cards ({config.CONTROL_MIN_COST}-{config.DEFAULT_MAX_MANA} mana), healing/armor, late-game value
            - **Midrange:** Mid-cost cards ({config.MIDRANGE_MIN_COST}-{config.MIDRANGE_MAX_COST} mana), balanced stats, flexible strategy

            **Important Constraints:**
            - You can modify any parameter: 'cost', 'damage', 'healing', 'armor'
            - Focus on cards that define archetype identity
            - Minimum values: cost=0, damage=0, healing=0, armor=0
            - Maximum values: cost={config.STAT_MAX_COST}, damage={config.STAT_MAX_DAMAGE}, healing={config.STAT_MAX_HEALING}, armor={config.STAT_MAX_ARMOR}
            - Propose 1-5 changes per iteration (prioritize archetype-defining cards)
            - Changes should improve fitness score (closer to balanced win rates)

            ## OUTPUT FORMAT

            Respond with a JSON object containing:

            {{
            "proposed_changes": [
                {{
                "card_name": "CardName",
                "parameter": "cost",
                "old_value": 5,
                "new_value": 4,
                "reasoning": "This aggro card is too expensive, reducing cost by 1 will strengthen aggro archetype which is currently underperforming at {state.current_metrics['aggro_wr'] if state.current_metrics else 'unknown'}% win rate"
                }}
            ],
            "predicted_fitness": 0.80,
            "reasoning": "Overall strategy: Aggro is underperforming, so I'm strengthening key aggro cards to bring its win rate up to the 45-55% target range",
            "confidence": 0.75,
            "alternative_approaches": [
                "Could weaken control cards instead, but strengthening aggro is more direct",
                "Could adjust midrange, but aggro needs the most help"
            ]
            }}

            **Required:**
            - `proposed_changes`: List of 1-5 specific card modifications targeting archetype balance
            - `predicted_fitness`: Your prediction of fitness score after these changes (0.0-1.0)
            - `reasoning`: Explain which archetype you're helping and why
            - `confidence`: Your confidence in this proposal (0.0-1.0)
            - `alternative_approaches`: Other archetype balancing strategies you considered

            Provide your response as valid JSON."""

        return prompt

    def _analyze_archetype_performance(self, state: BalanceState) -> str:
        """Analyze archetype-specific performance and card distribution.

        Args:
            state: Current balancing state

        Returns:
            Formatted string with archetype analysis
        """
        lines = []

        # Current win rates and diagnosis
        if state.current_metrics is not None:
            lines.append("## Archetype Win Rates")
            aggro_wr = state.current_metrics["aggro_wr"]
            control_wr = state.current_metrics["control_wr"]
            midrange_wr = state.current_metrics["midrange_wr"]

            target_min = state.balance_goals.target_winrate_min
            target_max = state.balance_goals.target_winrate_max

            # Diagnose each archetype
            lines.append(f"- Aggro: {aggro_wr:.2%} {'✓ BALANCED' if target_min <= aggro_wr <= target_max else '⚠ IMBALANCED'}")
            lines.append(f"- Control: {control_wr:.2%} {'✓ BALANCED' if target_min <= control_wr <= target_max else '⚠ IMBALANCED'}")
            lines.append(f"- Midrange: {midrange_wr:.2%} {'✓ BALANCED' if target_min <= midrange_wr <= target_max else '⚠ IMBALANCED'}")
            lines.append("")

            # Recommendations
            if aggro_wr < target_min:
                lines.append("⚠ **Aggro is underperforming** - Need to strengthen low-cost aggressive cards")
            elif aggro_wr > target_max:
                lines.append("⚠ **Aggro is overperforming** - Need to weaken or increase cost of aggressive cards")

            if control_wr < target_min:
                lines.append("⚠ **Control is underperforming** - Need to strengthen high-cost defensive cards")
            elif control_wr > target_max:
                lines.append("⚠ **Control is overperforming** - Need to weaken or decrease value of control cards")

            if midrange_wr < target_min:
                lines.append("⚠ **Midrange is underperforming** - Need to strengthen mid-cost versatile cards")
            elif midrange_wr > target_max:
                lines.append("⚠ **Midrange is overperforming** - Need to weaken mid-cost cards")

            lines.append("")

        # Card distribution by archetype
        lines.append("## Card Distribution by Archetype")
        lines.append("Card | Cost (Current) | Orig Cost | Damage | Healing | Armor | Archetype | Power/Cost")
        lines.append("-" * 100)

        # CRITICAL FIX: Build mapping of original costs from original_cards
        # This preserves archetype classification even as costs are modified during balancing
        original_costs = {card.name: card.cost for card in state.original_cards}

        # Categorize cards by ORIGINAL cost (archetype should stay fixed)
        cards = state.current_cards
        for card in cards:
            power = card.damage + card.healing + card.armor
            # Zero-cost cards have undefined efficiency - show "N/A"
            if card.cost > 0:
                efficiency_str = f"{power / card.cost:10.2f}"
            else:
                efficiency_str = "       N/A"

            # Get ORIGINAL cost for archetype classification
            original_cost = original_costs.get(card.name, card.cost)

            # Infer archetype from ORIGINAL cost using config thresholds
            # This prevents cards from "changing archetype" as we modify their costs
            if original_cost <= config.AGGRO_MAX_COST:
                archetype = "Aggro"
            elif original_cost >= config.CONTROL_MIN_COST:
                archetype = "Control"
            else:
                archetype = "Midrange"

            lines.append(
                f"{card.name:15s} | {card.cost:14d} | {original_cost:9d} | {card.damage:6d} | "
                f"{card.healing:7d} | {card.armor:5d} | {archetype:9s} | {efficiency_str}"
            )

        # Summary statistics by archetype (using ORIGINAL costs for classification)
        lines.append("")
        lines.append("## Archetype Summaries (Based on Original Costs)")

        aggro_cards = [c for c in cards if original_costs.get(c.name, c.cost) <= config.AGGRO_MAX_COST]
        control_cards = [c for c in cards if original_costs.get(c.name, c.cost) >= config.CONTROL_MIN_COST]
        midrange_cards = [
            c for c in cards
            if config.MIDRANGE_MIN_COST <= original_costs.get(c.name, c.cost) <= config.MIDRANGE_MAX_COST
        ]

        if aggro_cards:
            avg_aggro_damage = sum(c.damage for c in aggro_cards) / len(aggro_cards)
            lines.append(f"- Aggro Cards ({len(aggro_cards)}): Avg Damage = {avg_aggro_damage:.1f}")

        if control_cards:
            avg_control_healing = sum(c.healing for c in control_cards) / len(control_cards)
            avg_control_armor = sum(c.armor for c in control_cards) / len(control_cards)
            lines.append(f"- Control Cards ({len(control_cards)}): Avg Healing = {avg_control_healing:.1f}, Avg Armor = {avg_control_armor:.1f}")

        if midrange_cards:
            avg_midrange_power = sum(c.damage + c.healing + c.armor for c in midrange_cards) / len(midrange_cards)
            lines.append(f"- Midrange Cards ({len(midrange_cards)}): Avg Total Power = {avg_midrange_power:.1f}")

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

            # Validate all changes are for valid parameters
            valid_params = {CardParameter.COST, CardParameter.DAMAGE, CardParameter.HEALING, CardParameter.ARMOR}
            for change in changes:
                if change.parameter not in valid_params:
                    raise ValueError(
                        f"ArchetypeSpecificAgent can only modify {[p.value for p in valid_params]}, "
                        f"got '{change.parameter.value}' for {change.card_name}"
                    )

            # Extract other fields with proper type handling
            predicted_fitness_raw = response.get("predicted_fitness", 0.5)
            predicted_fitness = float(cast(SupportsFloat, predicted_fitness_raw)) if predicted_fitness_raw is not None else 0.5

            reasoning_raw = response.get("reasoning", "Archetype balancing strategy")
            reasoning = str(reasoning_raw) if reasoning_raw is not None else "Archetype balancing strategy"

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
