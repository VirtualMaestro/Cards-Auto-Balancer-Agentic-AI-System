"""Global Scaling Agent - Specializes in system-wide proportional adjustments.

This agent focuses on global power level adjustments and game pace tuning
through proportional scaling of all cards.
"""

import logging
from typing import SupportsFloat, cast

from src import config
from src.orchestration.agents.base_agent import StrategyAgent
from src.orchestration.errors import ProposalError
from src.orchestration.registry import AgentRegistry
from src.orchestration.types import AgentProposal, AgentType, CardModification, GamePaceDirective
from src.orchestration.state import BalanceState
from src.models.card import CardParameter

logger = logging.getLogger(__name__)


@AgentRegistry.register
class GlobalScalingAgent(StrategyAgent):
    """Agent specializing in system-wide proportional adjustments.

    This agent analyzes:
    - Overall game pace (average game duration)
    - Global power level (are all cards too weak or too strong?)
    - System-wide stat distributions
    - Need for uniform scaling vs targeted adjustments

    Strategy:
    - Identify if games are too fast or too slow
    - Propose proportional adjustments across multiple cards
    - Balance offensive vs defensive global power
    - Ensure game duration meets target goals
    """

    agent_id = AgentType.GLOBAL_SCALING
    agent_name = "Global Scaling Specialist"
    specialization = "System-wide proportional adjustments and game pace tuning"

    async def propose_changes(self, state: BalanceState) -> AgentProposal:
        """Propose global scaling adjustments to tune game pace.

        Analyzes overall game state and proposes proportional changes
        across multiple cards to adjust global power level.

        Args:
            state: Current balancing state

        Returns:
            AgentProposal with global scaling adjustments

        Raises:
            ProposalError: If proposal generation fails
        """
        try:
            # Build specialized prompt
            prompt = self._build_prompt(state)

            # Invoke LLM
            logger.debug(f"{self.agent_name}: Invoking LLM for global scaling analysis")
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
        """Build specialized prompt for global scaling analysis.

        Args:
            state: Current balancing state

        Returns:
            Formatted prompt for LLM
        """
        # Analyze global game state
        global_analysis = self._analyze_global_state(state)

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

        # Calculate archetype imbalance severity
        archetype_warning = ""
        if state.current_metrics is not None:
            aggro_wr = state.current_metrics.get("aggro_wr", 0.5)
            control_wr = state.current_metrics.get("control_wr", 0.5)
            midrange_wr = state.current_metrics.get("midrange_wr", 0.5)

            max_archetype_deviation = max(
                abs(aggro_wr - 0.5), abs(control_wr - 0.5), abs(midrange_wr - 0.5)
            )

            if max_archetype_deviation > config.GLOBAL_AGENT_ARCHETYPE_DEVIATION_THRESHOLD:
                archetype_warning = f"""
                ⚠️ **CRITICAL: Severe Archetype Imbalance Detected ({max_archetype_deviation*100:.1f}% deviation)**
                - Aggro: {aggro_wr:.2%}, Control: {control_wr:.2%}, Midrange: {midrange_wr:.2%}
                - **DEFER TO ARCHETYPE AGENT:** Propose NO changes this iteration.
                - The Archetype specialist agent will handle this imbalance.
                - Global scaling can make archetype imbalances worse.
                - Return empty proposed_changes: [] with reasoning explaining you are deferring.
                """

        prompt = f"""You are a **Global Scaling Specialist** for card game balancing.
            Your expertise: Analyzing overall game pace and proposing system-wide proportional adjustments.

            ## MULTI-AGENT CONTEXT

            **Important:** You are competing with 4 other specialized agents:
            - **Archetype Specialist** (handles aggro/control/midrange balance)
            - **Cost Adjustment Specialist** (handles mana cost optimization)
            - **Stats Balancing Specialist** (handles damage/healing/armor)
            - **Effects Specialist** (handles card effects like taunt, burn)

            Only ONE agent's proposal will be selected per iteration based on fitness improvement.
            **Focus on your specialty:** Global scaling and game pace.
            **Avoid recently modified cards** to prevent oscillation.
            {archetype_warning}

            ## CURRENT STATE

            **Iteration:** {state.iteration}/{state.max_iterations}

            **Current Metrics:**
            {metrics_str}

            **Balance Goals:**
            {goals_str}

            **Global State Analysis:**
            {global_analysis}

            ## YOUR TASK

            Analyze the global game state and propose proportional adjustments to tune overall game pace and power level.

            **Focus Areas:**
            1. Game duration (too fast = buff defense/healing, too slow = buff damage)
            2. Global power level (are all cards uniformly too weak or too strong?)
            3. Offensive vs defensive balance (damage vs healing/armor)
            4. System-wide stat distributions
            5. Need for proportional scaling across multiple cards

            **Global Scaling Strategies:**
            - **Games too fast (<target):** Increase healing/armor globally, reduce damage
            - **Games too slow (>target):** Increase damage globally, reduce healing/armor
            - **All archetypes weak:** Increase overall power (damage + healing + armor)
            - **Proportional adjustments:** Change multiple cards by small amounts (±1-2)

            **Important Constraints:**
            - You can modify any parameter: 'cost', 'damage', 'healing', 'armor'
            - Prefer proportional changes (multiple cards, small adjustments)
            - Minimum values: cost=0, damage=0, healing=0, armor=0
            - Maximum values: cost={config.STAT_MAX_COST}, damage={config.STAT_MAX_DAMAGE}, healing={config.STAT_MAX_HEALING}, armor={config.STAT_MAX_ARMOR}
            - Propose 1-5 changes per iteration (can affect same card type proportionally)
            - Changes should improve fitness score

            ## OUTPUT FORMAT

            Respond with a JSON object containing:

            {{
            "game_pace_directive": "{GamePaceDirective.SLOW_DOWN.value}",
            "proposed_changes": [
                {{
                "card_name": "CardName",
                "parameter": "healing",
                "old_value": 20,
                "new_value": 25,
                "reasoning": "Games are ending at 7.5 turns (below 8-12 target). Increasing healing by 5 to slow down game pace and help players survive longer."
                }}
            ],
            "predicted_fitness": 0.82,
            "reasoning": "Overall strategy: Games are 7.5 turns on average (below 8-12 target range). Games ending too fast. Applying proportional healing/armor increases OR damage reductions to slow down game pace and reach target duration.",
            "confidence": 0.70,
            "alternative_approaches": [
                "Could reduce damage instead of increasing healing",
                "Could increase armor on defensive minions"
            ]
            }}

            **Required:**
            - `game_pace_directive`: Must be "{GamePaceDirective.SLOW_DOWN.value}", "{GamePaceDirective.SPEED_UP.value}", or "{GamePaceDirective.BALANCED.value}"
              * "{GamePaceDirective.SLOW_DOWN.value}" if avg_turns < target_min (games too fast → increase healing/armor OR reduce damage)
              * "{GamePaceDirective.SPEED_UP.value}" if avg_turns > target_max (games too slow → increase damage OR reduce healing/armor)
              * "{GamePaceDirective.BALANCED.value}" if avg_turns within target range (no pace adjustment needed)
            - `proposed_changes`: List of 1-5 specific proportional modifications (MUST align with directive!)
            - `predicted_fitness`: Your prediction of fitness score after these changes (0.0-1.0)
            - `reasoning`: Explain the global issue and how proportional scaling addresses it
            - `confidence`: Your confidence in this proposal (0.0-1.0)
            - `alternative_approaches`: Other global scaling strategies you considered

            **CRITICAL: Your proposed_changes MUST match your game_pace_directive:**
            - "{GamePaceDirective.SLOW_DOWN.value}" → increase healing/armor OR decrease damage
            - "{GamePaceDirective.SPEED_UP.value}" → increase damage OR decrease healing/armor
            - "{GamePaceDirective.BALANCED.value}" → any global power level adjustments (no pace changes)

            Provide your response as valid JSON."""

        return prompt

    def _analyze_global_state(self, state: BalanceState) -> str:
        """Analyze global game state and power level.

        Args:
            state: Current balancing state

        Returns:
            Formatted string with global analysis
        """
        lines = []

        # Game pace analysis
        if state.current_metrics is not None:
            lines.append("## Game Pace Analysis")
            avg_turns = state.current_metrics["avg_turns"]
            target_min = state.balance_goals.target_turns_min
            target_max = state.balance_goals.target_turns_max

            if avg_turns < target_min:
                delta = target_min - avg_turns
                lines.append(f"⚠ **Games too FAST**: {avg_turns:.1f} turns (target: {target_min}-{target_max})")
                lines.append(f"   → {delta:.1f} turns below minimum")
                lines.append("   → **Recommendation:** Increase healing/armor globally OR reduce damage")
            elif avg_turns > target_max:
                delta = avg_turns - target_max
                lines.append(f"⚠ **Games too SLOW**: {avg_turns:.1f} turns (target: {target_min}-{target_max})")
                lines.append(f"   → {delta:.1f} turns above maximum")
                lines.append("   → **Recommendation:** Increase damage globally OR reduce healing/armor")
            else:
                lines.append(f"✓ **Game pace BALANCED**: {avg_turns:.1f} turns (target: {target_min}-{target_max})")
                lines.append("   → No global scaling needed for pace")

            lines.append("")

        # Global power level
        lines.append("## Global Power Level")
        cards = state.current_cards

        total_damage = sum(c.damage for c in cards)
        total_healing = sum(c.healing for c in cards)
        total_armor = sum(c.armor for c in cards)
        total_cost = sum(c.cost for c in cards)

        avg_damage = total_damage / len(cards) if cards else 0
        avg_healing = total_healing / len(cards) if cards else 0
        avg_armor = total_armor / len(cards) if cards else 0
        avg_cost = total_cost / len(cards) if cards else 0

        lines.append(f"- Average Damage: {avg_damage:.2f}")
        lines.append(f"- Average Healing: {avg_healing:.2f}")
        lines.append(f"- Average Armor: {avg_armor:.2f}")
        lines.append(f"- Average Cost: {avg_cost:.2f}")
        lines.append("")

        # Offensive vs Defensive balance
        offensive_power = total_damage
        defensive_power = total_healing + total_armor

        lines.append("## Offensive vs Defensive Balance")
        lines.append(f"- Total Offensive Power (Damage): {offensive_power}")
        lines.append(f"- Total Defensive Power (Healing + Armor): {defensive_power}")

        if offensive_power > defensive_power * config.GLOBAL_AGENT_POWER_RATIO_THRESHOLD:
            lines.append("⚠ **Heavily OFFENSIVE**: Games likely end fast due to high damage")
            lines.append("   → Consider global healing/armor buff OR damage nerf")
        elif defensive_power > offensive_power * config.GLOBAL_AGENT_POWER_RATIO_THRESHOLD:
            lines.append("⚠ **Heavily DEFENSIVE**: Games likely drag on due to high sustain")
            lines.append("   → Consider global damage buff OR healing/armor nerf")
        else:
            lines.append("✓ **Balanced offense/defense ratio**")

        lines.append("")

        # Card-by-card power summary
        lines.append("## Card Power Summary")
        lines.append("Card | Cost | Damage | Healing | Armor | Total | Power/Cost")
        lines.append("-" * 85)

        for card in cards:
            total_power = card.damage + card.healing + card.armor
            if card.cost > 0:
                power_per_cost = total_power / card.cost
                efficiency_str = f"{power_per_cost:10.2f}"
            else:
                efficiency_str = "       N/A"  # 0-cost cards excluded from efficiency

            lines.append(
                f"{card.name:15s} | {card.cost:4d} | {card.damage:6d} | "
                f"{card.healing:7d} | {card.armor:5d} | {total_power:5d} | {efficiency_str}"
            )

        # Global efficiency
        lines.append("")
        lines.append("## Global Efficiency")
        total_power = sum(c.damage + c.healing + c.armor for c in cards)

        # Exclude 0-cost cards from efficiency calculation (can't divide by zero)
        cards_with_cost = [c for c in cards if c.cost > 0]
        if cards_with_cost:
            avg_power_per_cost = sum(
                (c.damage + c.healing + c.armor) / c.cost
                for c in cards_with_cost
            ) / len(cards_with_cost)
        else:
            avg_power_per_cost = 0.0

        lines.append(f"- Total System Power: {total_power}")
        lines.append(f"- Average Power per Cost: {avg_power_per_cost:.2f}")

        # Note about excluded zero-cost cards
        zero_cost_cards = [c for c in cards if c.cost == 0]
        if zero_cost_cards:
            lines.append(f"- Note: {len(zero_cost_cards)} zero-cost card(s) excluded from efficiency calculation")

        if avg_power_per_cost < config.GLOBAL_AGENT_EFFICIENCY_MIN:
            lines.append("⚠ **Low global efficiency**: Cards may be overcosted or underpowered")
        elif avg_power_per_cost > config.GLOBAL_AGENT_EFFICIENCY_MAX:
            lines.append("⚠ **High global efficiency**: Cards may be undercosted or overpowered")
        else:
            lines.append("✓ **Reasonable global efficiency**")

        return "\n".join(lines)

    def _parse_response(self, response: dict[str, object]) -> AgentProposal:
        """Parse LLM response into AgentProposal.

        Args:
            response: Parsed JSON from LLM

        Returns:
            Structured AgentProposal

        Raises:
            ProposalError: If response is invalid or contradicts game_pace_directive
        """
        try:
            # Extract and validate game_pace_directive
            directive_raw = response.get("game_pace_directive", GamePaceDirective.BALANCED.value)
            if not isinstance(directive_raw, str):
                directive_raw = str(directive_raw) if directive_raw is not None else GamePaceDirective.BALANCED.value

            # Convert string to enum
            try:
                directive = GamePaceDirective(directive_raw.lower())
            except ValueError:
                valid_values = ", ".join(f"'{d.value}'" for d in GamePaceDirective)
                raise ValueError(
                    f"game_pace_directive must be one of {valid_values}, "
                    f"got '{directive_raw}'"
                )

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
                        f"GlobalScalingAgent can only modify {[p.value for p in valid_params]}, "
                        f"got '{change.parameter.value}' for {change.card_name}"
                    )

            # CRITICAL VALIDATION: Enforce game_pace_directive alignment
            # This prevents the backwards logic bug (increasing damage when games too fast)
            if directive == GamePaceDirective.SLOW_DOWN and len(changes) > 0:
                # Games too fast → must increase healing/armor OR decrease damage
                for change in changes:
                    is_increasing = change.new_value > change.old_value
                    is_decreasing = change.new_value < change.old_value

                    if change.parameter == CardParameter.DAMAGE and is_increasing:
                        raise ValueError(
                            f"CONTRADICTION: game_pace_directive='{directive.value}' but increasing damage "
                            f"('{change.card_name}' damage {change.old_value}→{change.new_value}). "
                            f"Games too fast → must DECREASE damage or INCREASE healing/armor!"
                        )
                    if change.parameter in {CardParameter.HEALING, CardParameter.ARMOR} and is_decreasing:
                        raise ValueError(
                            f"CONTRADICTION: game_pace_directive='{directive.value}' but decreasing {change.parameter.value} "
                            f"('{change.card_name}' {change.parameter.value} {change.old_value}→{change.new_value}). "
                            f"Games too fast → must INCREASE healing/armor or DECREASE damage!"
                        )

            elif directive == GamePaceDirective.SPEED_UP and len(changes) > 0:
                # Games too slow → must increase damage OR decrease healing/armor
                for change in changes:
                    is_increasing = change.new_value > change.old_value
                    is_decreasing = change.new_value < change.old_value

                    if change.parameter == CardParameter.DAMAGE and is_decreasing:
                        raise ValueError(
                            f"CONTRADICTION: game_pace_directive='{directive.value}' but decreasing damage "
                            f"('{change.card_name}' damage {change.old_value}→{change.new_value}). "
                            f"Games too slow → must INCREASE damage or DECREASE healing/armor!"
                        )
                    if change.parameter in {CardParameter.HEALING, CardParameter.ARMOR} and is_increasing:
                        raise ValueError(
                            f"CONTRADICTION: game_pace_directive='{directive.value}' but increasing {change.parameter.value} "
                            f"('{change.card_name}' {change.parameter.value} {change.old_value}→{change.new_value}). "
                            f"Games too slow → must DECREASE healing/armor or INCREASE damage!"
                        )

            # Extract other fields with proper type handling
            predicted_fitness_raw = response.get("predicted_fitness", 0.5)
            predicted_fitness = float(cast(SupportsFloat, predicted_fitness_raw)) if predicted_fitness_raw is not None else 0.5

            reasoning_raw = response.get("reasoning", "Global scaling strategy")
            reasoning = str(reasoning_raw) if reasoning_raw is not None else "Global scaling strategy"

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
