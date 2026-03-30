"""Effects Specialist Agent - Specializes in card effects optimization.

This agent focuses on balancing special card effects (taunt, burn, lifesteal, etc.)
to ensure effects provide appropriate value without dominating the game.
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
class EffectsSpecialistAgent(StrategyAgent):
    """Agent specializing in card effects optimization.

    This agent analyzes:
    - Special card effects (taunt, burn, lifesteal, etc.)
    - Effect synergies and power level
    - Cards with effects vs cards without
    - Effect cost-efficiency (are effects priced correctly?)

    Strategy:
    - Identify cards with powerful or weak effects
    - Ensure effects are costed appropriately
    - Balance effect prevalence (too many/too few cards with effects)
    - Adjust base stats to compensate for effect strength
    """

    agent_id = AgentType.EFFECTS_SPECIALIST
    agent_name = "Effects Optimization Specialist"
    specialization = "Card effects (taunt, burn, lifesteal) optimization and pricing"

    async def propose_changes(self, state: BalanceState) -> AgentProposal:
        """Propose effect-related adjustments to balance power levels.

        Analyzes cards with special effects and proposes stat/cost adjustments
        to ensure effects are appropriately valued.

        Args:
            state: Current balancing state

        Returns:
            AgentProposal with effect-related adjustments

        Raises:
            ProposalError: If proposal generation fails
        """
        try:
            # Build specialized prompt
            prompt = self._build_prompt(state)

            # Invoke LLM
            logger.debug(f"{self.agent_name}: Invoking LLM for effects analysis")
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
        """Build specialized prompt for effects analysis.

        Args:
            state: Current balancing state

        Returns:
            Formatted prompt for LLM
        """
        # Analyze card effects
        effects_analysis = self._analyze_card_effects(state.current_cards)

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

        prompt = f"""You are an **Effects Optimization Specialist** for card game balancing.

            Your expertise: Analyzing card effects (taunt, burn, lifesteal, etc.) and ensuring they're appropriately valued.

            ## MULTI-AGENT CONTEXT

            **Important:** You are competing with 4 other specialized agents:
            - **Archetype Specialist** (handles aggro/control/midrange balance)
            - **Global Scaling Specialist** (handles game pace and global power level)
            - **Cost Adjustment Specialist** (handles mana cost optimization)
            - **Stats Balancing Specialist** (handles damage/healing/armor)

            Only ONE agent's proposal will be selected per iteration based on fitness improvement.
            **Focus on your specialty:** Card effects optimization (taunt, burn, lifesteal, etc.).
            **Avoid recently modified cards** to prevent oscillation.

            ## CURRENT STATE

            **Iteration:** {state.iteration}/{state.max_iterations}

            **Current Metrics:**
            {metrics_str}

            **Balance Goals:**
            {goals_str}

            **Card Effects Analysis:**
            {effects_analysis}

            ## YOUR TASK

            Analyze card effects and propose adjustments to ensure effects are appropriately priced and balanced.

            **Focus Areas:**
            1. Cards with powerful effects but low cost/stats (underpriced effects)
            2. Cards with weak effects but high cost (overpriced effects)
            3. Effect prevalence (too many cards with same effect = less impactful)
            4. Effect synergies (burn + damage, taunt + armor, lifesteal + damage)
            5. Cards without effects (should have better base stats to compensate)

            **Effect Valuation Guidelines:**
            - **Taunt:** Defensive effect, should have lower damage but higher armor/healing
            - **Burn (1-8):** Damage-over-time, stronger burn levels (burn_5+) = card should cost more or have lower immediate damage
            - **Lifesteal:** Sustain effect, card should have moderate cost with balanced damage
            - **No Effects:** Cards should have 10-15% higher base stats to be competitive

            **Important Constraints:**
            - You can modify any parameter: 'cost', 'damage', 'healing', 'armor'
            - Focus on cards with strong effects or cards lacking effects
            - Minimum values: cost=0, damage=0, healing=0, armor=0
            - Maximum values: cost={config.STAT_MAX_COST}, damage={config.STAT_MAX_DAMAGE}, healing={config.STAT_MAX_HEALING}, armor={config.STAT_MAX_ARMOR}
            - Propose 1-5 changes per iteration (prioritize high-impact effect cards)
            - Changes should improve fitness score

            ## OUTPUT FORMAT

            Respond with a JSON object containing:

            {{
            "proposed_changes": [
                {{
                "card_name": "CardName",
                "parameter": "cost",
                "old_value": 3,
                "new_value": 4,
                "reasoning": "This card has Taunt + Burn effects making it very powerful, but only costs 3 mana. The effect combination is underpriced. Increasing cost by 1 to reflect effect value."
                }}
            ],
            "predicted_fitness": 0.78,
            "reasoning": "Overall strategy: Several cards with powerful effect combinations (taunt+burn, lifesteal+charge) are undercosted, giving them unfair advantage. Increasing their costs to properly price the effect value.",
            "confidence": 0.72,
            "alternative_approaches": [
                "Could reduce their base stats instead of increasing cost",
                "Could buff cards without effects to compete, but that inflates power level"
            ]
            }}

            **Required:**
            - `proposed_changes`: List of 1-5 specific effect-related modifications
            - `predicted_fitness`: Your prediction of fitness score after these changes (0.0-1.0)
            - `reasoning`: Explain which effects are mispriced and how you're fixing it
            - `confidence`: Your confidence in this proposal (0.0-1.0)
            - `alternative_approaches`: Other effect balancing strategies you considered

            Provide your response as valid JSON."""

        return prompt

    def _analyze_card_effects(self, cards: list[Card]) -> str:
        """Analyze card effects distribution and power level.

        Args:
            cards: Current cards

        Returns:
            Formatted string with effects analysis
        """
        lines = []

        # Categorize cards by effects
        cards_with_effects: dict[str, list[Card]] = {}
        cards_no_effects: list[Card] = []

        for card in cards:
            if card.effects:
                for effect in card.effects:
                    if effect not in cards_with_effects:
                        cards_with_effects[effect] = []
                    cards_with_effects[effect].append(card)
            else:
                cards_no_effects.append(card)

        # Effect distribution summary
        lines.append("## Effect Distribution")
        lines.append(f"- Cards WITH effects: {sum(len(cards_list) for cards_list in cards_with_effects.values())} card-effect instances")
        lines.append(f"- Cards WITHOUT effects: {len(cards_no_effects)} cards")
        lines.append("")

        for effect, effect_cards in sorted(cards_with_effects.items()):
            lines.append(f"- **{effect}**: {len(effect_cards)} cards")

        lines.append("")

        # Detailed card analysis
        lines.append("## Card Details (With Effects)")
        lines.append("Card | Cost | Damage | Healing | Armor | Effects | Power/Cost")
        lines.append("-" * 95)

        for card in cards:
            if card.effects:
                power = card.damage + card.healing + card.armor
                # Zero-cost cards have undefined efficiency - show "N/A"
                if card.cost > 0:
                    power_per_cost_str = f"{power / card.cost:10.2f}"
                else:
                    power_per_cost_str = "       N/A"
                effects_str = "|".join(card.effects)

                lines.append(
                    f"{card.name:15s} | {card.cost:4d} | {card.damage:6d} | "
                    f"{card.healing:7d} | {card.armor:5d} | {effects_str:20s} | {power_per_cost_str}"
                )

        lines.append("")
        lines.append("## Cards Without Effects (Baseline)")
        lines.append("Card | Cost | Damage | Healing | Armor | Power/Cost")
        lines.append("-" * 70)

        for card in cards_no_effects:
            power = card.damage + card.healing + card.armor
            # Zero-cost cards have undefined efficiency - show "N/A"
            if card.cost > 0:
                power_per_cost_str = f"{power / card.cost:10.2f}"
            else:
                power_per_cost_str = "       N/A"

            lines.append(
                f"{card.name:15s} | {card.cost:4d} | {card.damage:6d} | "
                f"{card.healing:7d} | {card.armor:5d} | {power_per_cost_str}"
            )

        # Effect power analysis
        lines.append("")
        lines.append("## Effect Power Analysis")

        # Initialize baseline ratio (used later for multi-effect analysis)
        avg_no_effect_ratio = 0.0

        # Filter out zero-cost cards for meaningful ratio calculation
        valid_no_effect_cards = [c for c in cards_no_effects if c.cost > 0]
        skipped_zero_cost = len(cards_no_effects) - len(valid_no_effect_cards)

        if valid_no_effect_cards:
            avg_no_effect_power = sum(c.damage + c.healing + c.armor for c in valid_no_effect_cards) / len(valid_no_effect_cards)
            avg_no_effect_cost = sum(c.cost for c in valid_no_effect_cards) / len(valid_no_effect_cards)
            avg_no_effect_ratio = avg_no_effect_power / avg_no_effect_cost

            lines.append(f"- Average Power/Cost (No Effects): {avg_no_effect_ratio:.2f}")
            if skipped_zero_cost > 0:
                lines.append(f"  (Note: {skipped_zero_cost} zero-cost card(s) excluded from ratio)")
            lines.append("")

            for effect, effect_cards in sorted(cards_with_effects.items()):
                # Filter out zero-cost cards for this effect category
                valid_effect_cards = [c for c in effect_cards if c.cost > 0]
                if valid_effect_cards:
                    avg_effect_power = sum(c.damage + c.healing + c.armor for c in valid_effect_cards) / len(valid_effect_cards)
                    avg_effect_cost = sum(c.cost for c in valid_effect_cards) / len(valid_effect_cards)
                    avg_effect_ratio = avg_effect_power / avg_effect_cost

                    comparison = avg_effect_ratio / avg_no_effect_ratio if avg_no_effect_ratio > 0 else 1.0

                    if comparison > 1.1:
                        status = "⚠ OVERSTATTED (effect may be underpriced)"
                    elif comparison < 0.9:
                        status = "✓ UNDERSTATTED (effect is priced in)"
                    else:
                        status = "✓ BALANCED"

                    skipped_effect = len(effect_cards) - len(valid_effect_cards)
                    skip_note = f" ({skipped_effect} zero-cost excluded)" if skipped_effect > 0 else ""
                    lines.append(f"- **{effect}**: Power/Cost = {avg_effect_ratio:.2f} ({comparison:.1%} of baseline) - {status}{skip_note}")
                else:
                    lines.append(f"- **{effect}**: Power/Cost = N/A (all {len(effect_cards)} card(s) are zero-cost)")

        elif cards_no_effects:
            lines.append(f"⚠ No valid baseline cards (all {len(cards_no_effects)} are zero-cost)")
        else:
            lines.append("⚠ No cards without effects found - cannot establish baseline")

        # Effect combination analysis
        lines.append("")
        lines.append("## Effect Combinations")
        multi_effect_cards = [c for c in cards if len(c.effects) > 1]

        if multi_effect_cards:
            lines.append(f"Cards with MULTIPLE effects: {len(multi_effect_cards)}")
            for card in multi_effect_cards:
                power = card.damage + card.healing + card.armor
                effects_str = " + ".join(card.effects)
                # Zero-cost cards have undefined efficiency - show "N/A"
                if card.cost > 0:
                    power_per_cost = power / card.cost
                    lines.append(f"  - {card.name}: {effects_str} (Power/Cost: {power_per_cost:.2f})")
                    # Only compare if we have a valid baseline
                    if avg_no_effect_ratio > 0 and power_per_cost > avg_no_effect_ratio * 1.2:
                        lines.append(f"    ⚠ Potentially UNDERPRICED for {len(card.effects)} effects")
                else:
                    lines.append(f"  - {card.name}: {effects_str} (Power/Cost: N/A - zero cost)")
        else:
            lines.append("No cards with multiple effects")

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
                        f"EffectsSpecialistAgent can only modify {[p.value for p in valid_params]}, "
                        f"got '{change.parameter.value}' for {change.card_name}"
                    )

            # Extract other fields with proper type handling
            predicted_fitness_raw = response.get("predicted_fitness", 0.5)
            predicted_fitness = float(cast(SupportsFloat, predicted_fitness_raw)) if predicted_fitness_raw is not None else 0.5

            reasoning_raw = response.get("reasoning", "Effects balancing strategy")
            reasoning = str(reasoning_raw) if reasoning_raw is not None else "Effects balancing strategy"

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
